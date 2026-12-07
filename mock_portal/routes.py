import os
import re
import json
import uuid
import datetime
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field, AliasChoices
from pypdf import PdfReader

from mock_portal.database import get_db_connection
from app.tools.gemini_helper import generate_with_gemini

router = APIRouter()

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB limit


# ============================================================
# REQUEST & RESPONSE MODELS
# ============================================================

class StudentRegisterRequest(BaseModel):
    student_id: Optional[str] = None
    name: str
    email: Optional[str] = None
    education: Optional[str] = Field(default=None, validation_alias=AliasChoices("education", "field_of_study"))
    state: Optional[str] = None
    annual_income: Optional[int] = Field(default=None, validation_alias=AliasChoices("annual_income", "annual_family_income"))
    category: Optional[str] = None
    cgpa: Optional[float] = Field(default=None, validation_alias=AliasChoices("cgpa", "current_cgpa"))


class EligibilityCheckRequest(BaseModel):
    student_id: str
    scholarship_id: str


class BatchEligibilityRequest(BaseModel):
    student_id: str
    scholarship_ids: List[str]


class ApplicationDraftRequest(BaseModel):
    student_id: str
    scholarship_id: str


class ApplicationSubmitRequest(BaseModel):
    application_id: str
    student_id: str
    scholarship_id: str
    intent_token: Optional[Any] = None
    armoriq_decision: str = "ALLOW"


# ============================================================
# STUDENT PROFILE ROUTES
# ============================================================

@router.post("/api/student/register")
def register_or_update_student(req: StudentRegisterRequest):
    conn = get_db_connection()
    sid = req.student_id or f"student-{uuid.uuid4().hex[:12]}"

    existing = conn.execute("SELECT * FROM students WHERE student_id = ?", (sid,)).fetchone()
    docs = []
    if existing:
        ex_dict = dict(existing)
        if ex_dict.get("documents_json"):
            try:
                docs = json.loads(ex_dict["documents_json"])
            except Exception:
                docs = []

    conn.execute("""
        INSERT OR REPLACE INTO students 
        (student_id, name, education, state, annual_income, category, cgpa, documents_json, email)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        sid,
        req.name,
        req.education,
        req.state,
        req.annual_income,
        req.category,
        req.cgpa,
        json.dumps(docs),
        req.email,
    ))
    conn.commit()
    conn.close()

    return {
        "success": True,
        "student_id": sid,
        "name": req.name,
        "email": req.email,
        "state": req.state,
        "education": req.education,
        "annual_income": req.annual_income,
        "category": req.category,
        "cgpa": req.cgpa,
        "documents": docs,
        "message": f"Student profile '{req.name}' successfully registered."
    }


@router.get("/api/student/{student_id}")
def get_student(student_id: str):
    conn = get_db_connection()
    student = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    conn.close()
    if not student:
        raise HTTPException(status_code=404, detail=f"Student '{student_id}' not found")

    res = dict(student)
    res["documents"] = json.loads(res["documents_json"]) if res.get("documents_json") else []
    if "documents_json" in res:
        del res["documents_json"]
    return res


# ============================================================
# DOCUMENT UPLOAD WITH SECURITY CHECKS
# ============================================================

@router.post("/api/documents/upload")
async def upload_and_parse_document(
    student_id: str = Form(...),
    doc_type: str = Form("general"),
    file: UploadFile = File(...)
):
    orig_filename = os.path.basename(file.filename or "document.pdf")
    ext = os.path.splitext(orig_filename)[1].lower()
    if ext != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files (.pdf) are supported.")

    upload_dir = os.getenv(
        "SCHOLARSHIP_UPLOAD_DIR",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads"),
    )
    os.makedirs(upload_dir, exist_ok=True)

    safe_name = f"{uuid.uuid4().hex}.pdf"
    file_path = os.path.join(upload_dir, safe_name)

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail=f"File exceeds maximum allowed size of {MAX_FILE_SIZE // (1024*1024)}MB.")

    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid PDF file: Missing %PDF- magic bytes header.")

    with open(file_path, "wb") as f:
        f.write(content)

    extracted_text = ""
    pdf_note = ""
    try:
        reader = PdfReader(file_path)
        for page in reader.pages:
            extracted_text += page.extract_text() or ""
    except Exception as e:
        pdf_note = f"PDF text extraction note: {e}"

    suggested_meta: Dict[str, Any] = {}
    if len(extracted_text.strip()) > 10:
        prompt = (
            f"Extract document metadata for verification. Document type: {doc_type}.\n"
            f"Text:\n{extracted_text[:2500]}\n"
            f"Return JSON with nullable keys: annual_income (int), state (string), cgpa (float)."
        )
        resp_text, _ = generate_with_gemini(prompt, response_mime_type="application/json")
        if resp_text:
            try:
                parsed = json.loads(resp_text)
                if isinstance(parsed, dict):
                    suggested_meta = {k: v for k, v in parsed.items() if v is not None}
            except Exception as e:
                suggested_meta = {"note": str(e)}

    doc_id = f"doc-{uuid.uuid4().hex[:12]}"
    uploaded_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    snippet_clean = extracted_text[:300] if extracted_text else pdf_note[:300]

    conn = get_db_connection()
    conn.execute("""
        INSERT INTO student_documents
        (doc_id, student_id, doc_type, original_filename, stored_name, extracted_text_snippet, uploaded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (doc_id, student_id, doc_type, orig_filename, safe_name, snippet_clean, uploaded_at))

    student = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    if student:
        st_dict = dict(student)
        existing_docs = json.loads(st_dict["documents_json"]) if st_dict.get("documents_json") else []
        if orig_filename not in existing_docs:
            existing_docs.append(orig_filename)
        if doc_type and f"{doc_type}.pdf" not in existing_docs:
            existing_docs.append(f"{doc_type}.pdf")

        conn.execute("UPDATE students SET documents_json = ? WHERE student_id = ?", (json.dumps(existing_docs), student_id))
    conn.commit()
    conn.close()

    return {
        "success": True,
        "status": "uploaded",
        "doc_id": doc_id,
        "stored_name": safe_name,
        "original_filename": orig_filename,
        "doc_type": doc_type,
        "uploaded_at": uploaded_at,
        "extracted_text_snippet": snippet_clean,
        "suggested_profile_updates": suggested_meta,
        "message": f"Document '{orig_filename}' uploaded. Suggestions extracted for confirmation."
    }


@router.get("/api/documents/{student_id}")
def list_student_documents(student_id: str):
    conn = get_db_connection()
    rows = conn.execute(
        "SELECT * FROM student_documents WHERE student_id = ? ORDER BY uploaded_at DESC",
        (student_id,),
    ).fetchall()
    student_row = conn.execute("SELECT documents_json FROM students WHERE student_id = ?", (student_id,)).fetchone()
    conn.close()

    docs = [dict(r) for r in rows]
    tracked_names = set()
    for d in docs:
        tracked_names.add(d.get("original_filename"))
        if d.get("doc_type"):
            tracked_names.add(f"{d['doc_type']}.pdf")

    if student_row and student_row["documents_json"]:
        try:
            legacy = json.loads(student_row["documents_json"])
            for idx, fname in enumerate(legacy):
                if fname not in tracked_names:
                    docs.append({
                        "doc_id": f"legacy-{idx}-{fname}",
                        "student_id": student_id,
                        "doc_type": "legacy",
                        "original_filename": fname,
                        "stored_name": fname,
                        "extracted_text_snippet": "",
                        "uploaded_at": "",
                    })
        except Exception:
            pass
    return {"student_id": student_id, "documents": docs}


@router.delete("/api/documents/{student_id}/{doc_id}")
def delete_student_document(student_id: str, doc_id: str):
    conn = get_db_connection()
    row = conn.execute(
        "SELECT * FROM student_documents WHERE student_id = ? AND doc_id = ?",
        (student_id, doc_id),
    ).fetchone()
    student_row = conn.execute("SELECT documents_json FROM students WHERE student_id = ?", (student_id,)).fetchone()

    if not row:
        # Handle legacy string entries cleanly if needed
        if student_row and student_row["documents_json"]:
            docs_list = json.loads(student_row["documents_json"])
            prefix_match = [d for d in docs_list if f"legacy-{docs_list.index(d)}-{d}" == doc_id or d == doc_id]
            if prefix_match:
                remaining = [d for d in docs_list if d not in prefix_match]
                conn.execute("UPDATE students SET documents_json = ? WHERE student_id = ?", (json.dumps(remaining), student_id))
                conn.commit()
                conn.close()
                return {"success": True, "deleted_doc_id": doc_id, "documents": remaining}
        conn.close()
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found for student '{student_id}'.")

    doc_dict = dict(row)
    conn.execute("DELETE FROM student_documents WHERE student_id = ? AND doc_id = ?", (student_id, doc_id))

    other_rows = conn.execute(
        "SELECT original_filename, doc_type FROM student_documents WHERE student_id = ?",
        (student_id,),
    ).fetchall()
    still_present = set()
    for r in other_rows:
        still_present.add(r["original_filename"])
        if r["doc_type"]:
            still_present.add(f"{r['doc_type']}.pdf")

    remaining_docs = []
    if student_row and student_row["documents_json"]:
        try:
            existing_docs = json.loads(student_row["documents_json"])
            to_drop = {doc_dict["original_filename"]}
            if doc_dict.get("doc_type"):
                to_drop.add(f"{doc_dict['doc_type']}.pdf")
            for item in existing_docs:
                if item in to_drop and item not in still_present:
                    continue
                remaining_docs.append(item)
            conn.execute("UPDATE students SET documents_json = ? WHERE student_id = ?", (json.dumps(remaining_docs), student_id))
        except Exception:
            pass

    conn.commit()
    conn.close()

    upload_dir = os.getenv(
        "SCHOLARSHIP_UPLOAD_DIR",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads"),
    )
    safe_stored = os.path.basename(doc_dict.get("stored_name") or "")
    if safe_stored:
        disk_path = os.path.join(upload_dir, safe_stored)
        if os.path.isfile(disk_path):
            try:
                os.remove(disk_path)
            except Exception:
                pass

    return {
        "success": True,
        "deleted_doc_id": doc_id,
        "documents": remaining_docs,
    }


# ============================================================
# SCHOLARSHIPS DIRECTORY & PERSISTENCE
# ============================================================

def persist_scholarship_record(sch: Dict[str, Any]):
    conn = get_db_connection()
    conn.execute("""
        INSERT OR REPLACE INTO scholarships 
        (scholarship_id, name, scholarship_type, eligible_states_json, eligible_fields_json,
         income_limit, min_cgpa, amount, deadline, required_documents_json,
         source_name, source_url, provider, description, fetched_at, evidence_json, apply_url, criteria_flags_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        sch["scholarship_id"],
        sch["name"],
        sch.get("scholarship_type"),
        json.dumps(sch.get("eligible_states")) if sch.get("eligible_states") is not None else None,
        json.dumps(sch.get("eligible_fields")) if sch.get("eligible_fields") is not None else None,
        sch.get("income_limit"),
        sch.get("min_cgpa"),
        sch.get("amount"),
        sch.get("deadline"),
        json.dumps(sch.get("required_documents")) if sch.get("required_documents") is not None else None,
        sch.get("source_name") or sch.get("source"),
        sch.get("source_url"),
        sch.get("provider"),
        sch.get("description"),
        sch.get("fetched_at"),
        json.dumps(sch.get("evidence")) if sch.get("evidence") is not None else None,
        sch.get("apply_url") or sch.get("source_url"),
        json.dumps(sch.get("criteria_flags")) if sch.get("criteria_flags") is not None else None,
    ))
    conn.commit()
    conn.close()


@router.get("/api/scholarships")
def list_scholarships(scholarship_type: Optional[str] = None, state: Optional[str] = None):
    conn = get_db_connection()
    query = "SELECT * FROM scholarships WHERE 1=1"
    params = []

    if scholarship_type and scholarship_type.lower() != "all":
        query += " AND scholarship_type = ?"
        params.append(scholarship_type.lower())

    rows = conn.execute(query, params).fetchall()
    conn.close()

    results = []
    for r in rows:
        item = dict(r)
        item["eligible_states"] = json.loads(item["eligible_states_json"]) if item.get("eligible_states_json") else None
        item["eligible_fields"] = json.loads(item["eligible_fields_json"]) if item.get("eligible_fields_json") else None
        item["required_documents"] = json.loads(item["required_documents_json"]) if item.get("required_documents_json") else None
        item["evidence"] = json.loads(item["evidence_json"]) if item.get("evidence_json") else {}
        item["criteria_flags"] = json.loads(item["criteria_flags_json"]) if item.get("criteria_flags_json") else {}

        if state and item["eligible_states"]:
            norm_states = [s.strip().lower() for s in item["eligible_states"]]
            if not any(s in ("all india", "all states", "india") for s in norm_states) and state.strip().lower() not in norm_states:
                continue

        results.append(item)
    return results


@router.get("/api/scholarships/search")
def search_scholarships_endpoint(
    type: Optional[str] = "government",
    state: Optional[str] = None,
    field: Optional[str] = None,
    q: Optional[str] = None,
    refresh: bool = False,
):
    from app.tools.live_web_search import LiveWebScholarshipSearchTool
    tool = LiveWebScholarshipSearchTool()
    discovered = tool.search_live_web(
        query=q or "",
        state=state,
        field=field,
        scholarship_type=type or "government",
        force_refresh=refresh,
    )
    for item in discovered:
        persist_scholarship_record(item)

    return {
        "results": discovered,
        "scholarships": discovered,
        "count": len(discovered),
        "reason": tool.last_reason
    }


@router.get("/api/scholarships/{scholarship_id}")
def get_scholarship_details(scholarship_id: str):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM scholarships WHERE scholarship_id = ?", (scholarship_id,)).fetchone()
    conn.close()

    if not row:
        raise HTTPException(status_code=404, detail=f"Scholarship '{scholarship_id}' not found.")

    item = dict(row)
    item["eligible_states"] = json.loads(item["eligible_states_json"]) if item.get("eligible_states_json") else None
    item["eligible_fields"] = json.loads(item["eligible_fields_json"]) if item.get("eligible_fields_json") else None
    item["required_documents"] = json.loads(item["required_documents_json"]) if item.get("required_documents_json") else None
    item["evidence"] = json.loads(item["evidence_json"]) if item.get("evidence_json") else {}
    item["criteria_flags"] = json.loads(item["criteria_flags_json"]) if item.get("criteria_flags_json") else {}
    return item


# ============================================================
# THREE-VALUED ELIGIBILITY VERIFICATION
# ============================================================

_ALL_INDIA_ALIASES = {"all india", "pan india", "national", "india", "all states", "any state"}

_FIELD_CLUSTERS = [
    {"engineering", "b tech", "btech", "b e", "m tech", "mtech", "computer science", "cse", "information technology", "software", "ece", "electronics", "mechanical", "civil", "electrical", "stem", "technical", "polytechnic"},
    {"medical", "mbbs", "bds", "bams", "bhms", "nursing", "pharmacy", "b pharm", "mpharm", "neet", "healthcare", "medicine", "health sciences"},
    {"science", "b sc", "bsc", "m sc", "msc", "physics", "chemistry", "mathematics", "math", "biology", "biotech", "biotechnology", "life sciences", "stem"},
    {"commerce", "b com", "bcom", "m com", "mcom", "bba", "mba", "management", "finance", "accounting", "economics", "business"},
    {"arts", "humanities", "b a", "m a", "literature", "history", "political science", "sociology", "law", "llb", "social sciences"},
    {"school", "class 1", "class 2", "class 3", "class 4", "class 5", "class 6", "class 7", "class 8", "class 9", "class 10", "class 11", "class 12", "10th", "12th", "high school", "higher secondary", "pre matric", "post matric"},
]

_UG_SCHOLARSHIP_TOKENS = {"undergraduate", "ug", "bachelor", "bachelors", "graduation"}
_UG_STUDENT_TOKENS = {"undergraduate", "ug", "bachelor", "bachelors", "graduation", "b tech", "btech", "b e", "b sc", "bsc", "b com", "bcom", "b a", "bca", "bba", "mbbs", "bds", "engineering", "computer science", "medical"}
_PG_TOKENS = {"postgraduate", "pg", "master", "masters", "m tech", "mtech", "m sc", "msc", "m com", "mcom", "mba", "mca", "m a", "phd", "doctorate"}

_DOC_CATEGORIES = {
    "aadhaar": {"aadhaar", "aadhar", "uidai", "identity proof", "id proof", "govt id", "government id", "pan card"},
    "income": {"income certificate", "income proof", "family income", "salary slip", "itr", "form 16"},
    "marksheet": {"marksheet", "mark sheet", "marks card", "grade card", "transcript", "academic record", "scorecard", "report card"},
    "domicile": {"domicile", "residence certificate", "resident certificate", "nativity"},
    "caste": {"caste", "category certificate", "sc st", "obc", "ews", "minority"},
    "bank": {"bank", "passbook", "cancelled cheque", "account details"},
    "admission": {"bonafide", "admission", "enrollment", "enrolment", "college id", "student id", "fee receipt"},
    "photo": {"photo", "photograph", "passport size"},
    "disability": {"disability", "udid", "pwd"},
}


def _norm_token(val: str) -> str:
    cleaned = re.sub(r'[.\-_/]+', ' ', val.lower().replace('.pdf', ''))
    return re.sub(r'\s+', ' ', cleaned).strip()


def _has_whole_token(text_norm: str, token_norm: str) -> bool:
    return bool(re.search(r'(?<!\w)' + re.escape(token_norm) + r'(?!\w)', text_norm))


def _states_match(student_state: str, eligible_states: List[str]) -> bool:
    st_low = student_state.strip().lower()
    elig_low = [str(s).strip().lower() for s in eligible_states if s]
    if any(alias in elig_low for alias in _ALL_INDIA_ALIASES):
        return True
    return st_low in elig_low


def _fields_match(student_edu: str, eligible_fields: List[str]) -> bool:
    st_low = _norm_token(student_edu)
    generic_open = {"all", "any", "all streams", "all fields", "all courses", "all subjects", "general"}
    for field in eligible_fields:
        f_low = _norm_token(str(field))
        if not f_low:
            continue
        if f_low in generic_open:
            return True
        if f_low in st_low or (len(st_low) >= 3 and st_low in f_low):
            return True
        # One-way degree level match when scholarship explicitly opens to general Undergraduate / Postgraduate
        if any(_has_whole_token(f_low, tok) for tok in _UG_SCHOLARSHIP_TOKENS):
            if any(_has_whole_token(st_low, tok) for tok in _UG_STUDENT_TOKENS) and not any(_has_whole_token(st_low, p) for p in _PG_TOKENS):
                return True
        if any(_has_whole_token(f_low, p) for p in _PG_TOKENS) and f_low in {"postgraduate", "pg", "master", "masters"}:
            if any(_has_whole_token(st_low, p) for p in _PG_TOKENS):
                return True
        for cluster in _FIELD_CLUSTERS:
            st_in = any(_has_whole_token(st_low, tok) for tok in cluster)
            f_in = any(_has_whole_token(f_low, tok) for tok in cluster)
            if st_in and f_in:
                return True
    return False


def _doc_matches(req_doc: str, student_docs: List[str]) -> bool:
    req_clean = _norm_token(req_doc)
    for sd in student_docs:
        sd_clean = _norm_token(str(sd))
        if not sd_clean:
            continue
        if req_clean in sd_clean:
            return True
        if len(sd_clean) >= 4 and sd_clean in req_clean:
            return True
        for cat, keywords in _DOC_CATEGORIES.items():
            req_hit = any(kw in req_clean for kw in keywords)
            sd_hit = any(kw in sd_clean for kw in keywords)
            if req_hit and sd_hit:
                if cat == "marksheet":
                    req_10 = "10" in req_clean
                    req_12 = "12" in req_clean
                    sd_10 = "10" in sd_clean
                    sd_12 = "12" in sd_clean
                    if (req_10 and sd_12 and not sd_10) or (req_12 and sd_10 and not sd_12):
                        continue
                return True
    return False


@router.post("/api/eligibility/check")
def check_eligibility(req: EligibilityCheckRequest):
    conn = get_db_connection()
    student = conn.execute("SELECT * FROM students WHERE student_id = ?", (req.student_id,)).fetchone()
    scholarship = conn.execute("SELECT * FROM scholarships WHERE scholarship_id = ?", (req.scholarship_id,)).fetchone()
    conn.close()

    if not student:
        raise HTTPException(status_code=404, detail=f"Student '{req.student_id}' not found.")
    if not scholarship:
        raise HTTPException(status_code=404, detail=f"Scholarship '{req.scholarship_id}' not found.")

    st = dict(student)
    sc = dict(scholarship)

    eligible_states = json.loads(sc["eligible_states_json"]) if sc.get("eligible_states_json") else None
    eligible_fields = json.loads(sc["eligible_fields_json"]) if sc.get("eligible_fields_json") else None
    required_docs = json.loads(sc["required_documents_json"]) if sc.get("required_documents_json") else None
    student_docs = json.loads(st["documents_json"]) if st.get("documents_json") else []
    evidence = json.loads(sc["evidence_json"]) if sc.get("evidence_json") else {}
    criteria_flags = json.loads(sc["criteria_flags_json"]) if sc.get("criteria_flags_json") else {}

    criteria: Dict[str, Dict[str, Any]] = {}
    rejection_reasons = []

    # 1. State Verification
    if eligible_states is None or len(eligible_states) == 0:
        criteria["state"] = {
            "criterion": "state",
            "status": "unknown",
            "reason": "No geographic restrictions stated on source.",
            "evidence": evidence.get("eligible_states")
        }
    elif not st.get("state"):
        criteria["state"] = {
            "criterion": "state",
            "status": "unknown",
            "reason": "Student state is not specified in profile.",
            "evidence": None
        }
    elif _states_match(st["state"], eligible_states):
        criteria["state"] = {
            "criterion": "state",
            "status": "pass",
            "reason": f"Student state '{st['state']}' matches eligible states: {eligible_states}",
            "evidence": evidence.get("eligible_states")
        }
    else:
        criteria["state"] = {
            "criterion": "state",
            "status": "fail",
            "reason": f"State mismatch: Student is from '{st['state']}', scholarship requires {eligible_states}",
            "evidence": evidence.get("eligible_states")
        }
        rejection_reasons.append(criteria["state"]["reason"])

    # 2. Income Verification (distinguishing verified 'not_required' from unstated 'unknown')
    if sc.get("income_limit") is None:
        if criteria_flags.get("income_limit") == "not_required" and evidence.get("income_limit"):
            criteria["income"] = {
                "criterion": "income",
                "status": "pass",
                "reason": "Verified from source: no income limit required.",
                "evidence": evidence.get("income_limit")
            }
        else:
            criteria["income"] = {
                "criterion": "income",
                "status": "unknown",
                "reason": "No income limit stated on source.",
                "evidence": evidence.get("income_limit")
            }
    elif st.get("annual_income") is None:
        criteria["income"] = {
            "criterion": "income",
            "status": "unknown",
            "reason": "Student annual income is not specified in profile.",
            "evidence": None
        }
    elif st["annual_income"] <= sc["income_limit"]:
        criteria["income"] = {
            "criterion": "income",
            "status": "pass",
            "reason": f"Income verified: Student income ₹{st['annual_income']:,} <= Limit ₹{sc['income_limit']:,}",
            "evidence": evidence.get("income_limit")
        }
    else:
        criteria["income"] = {
            "criterion": "income",
            "status": "fail",
            "reason": f"Income limit exceeded: Student income ₹{st['annual_income']:,} > Limit ₹{sc['income_limit']:,}",
            "evidence": evidence.get("income_limit")
        }
        rejection_reasons.append(criteria["income"]["reason"])

    # 3. Field Verification
    if eligible_fields is None or len(eligible_fields) == 0:
        criteria["field"] = {
            "criterion": "field",
            "status": "unknown",
            "reason": "No eligible academic fields stated on source.",
            "evidence": evidence.get("eligible_fields")
        }
    elif not st.get("education"):
        criteria["field"] = {
            "criterion": "field",
            "status": "unknown",
            "reason": "Student education field is not specified in profile.",
            "evidence": None
        }
    else:
        if _fields_match(st["education"], eligible_fields):
            criteria["field"] = {
                "criterion": "field",
                "status": "pass",
                "reason": f"Education field '{st['education']}' matches eligible fields: {eligible_fields}",
                "evidence": evidence.get("eligible_fields")
            }
        else:
            criteria["field"] = {
                "criterion": "field",
                "status": "fail",
                "reason": f"Field mismatch: Student education '{st['education']}' does not match {eligible_fields}",
                "evidence": evidence.get("eligible_fields")
            }
            rejection_reasons.append(criteria["field"]["reason"])

    # 4. CGPA Verification (distinguishing verified 'not_required' from unstated 'unknown')
    if sc.get("min_cgpa") is None:
        if criteria_flags.get("min_cgpa") == "not_required" and evidence.get("min_cgpa"):
            criteria["cgpa"] = {
                "criterion": "cgpa",
                "status": "pass",
                "reason": "Verified from source: no minimum CGPA/marks required.",
                "evidence": evidence.get("min_cgpa")
            }
        else:
            criteria["cgpa"] = {
                "criterion": "cgpa",
                "status": "unknown",
                "reason": "No CGPA requirement stated on source.",
                "evidence": evidence.get("min_cgpa")
            }
    elif st.get("cgpa") is None:
        criteria["cgpa"] = {
            "criterion": "cgpa",
            "status": "unknown",
            "reason": "Student CGPA is not specified in profile.",
            "evidence": None
        }
    elif st["cgpa"] >= sc["min_cgpa"]:
        criteria["cgpa"] = {
            "criterion": "cgpa",
            "status": "pass",
            "reason": f"CGPA verified: Student CGPA {st['cgpa']} >= Minimum {sc['min_cgpa']}",
            "evidence": evidence.get("min_cgpa")
        }
    else:
        criteria["cgpa"] = {
            "criterion": "cgpa",
            "status": "fail",
            "reason": f"CGPA below cutoff: Student CGPA {st['cgpa']} < Required {sc['min_cgpa']}",
            "evidence": evidence.get("min_cgpa")
        }
        rejection_reasons.append(criteria["cgpa"]["reason"])

    # 5. Documents Verification
    missing_docs = []
    if required_docs:
        for req_doc in required_docs:
            if not _doc_matches(req_doc, student_docs):
                missing_docs.append(req_doc)

        if missing_docs:
            criteria["documents"] = {
                "criterion": "documents",
                "status": "fail",
                "reason": f"Missing required documents: {missing_docs}",
                "evidence": f"Required: {required_docs}"
            }
            rejection_reasons.append(f"Missing required documents: {missing_docs}")
        else:
            criteria["documents"] = {
                "criterion": "documents",
                "status": "pass",
                "reason": "All required documents are present.",
                "evidence": f"Attached: {student_docs}"
            }
    else:
        criteria["documents"] = {
            "criterion": "documents",
            "status": "unknown",
            "reason": "No specific document requirements stated on source.",
            "evidence": None
        }

    has_fail = any(c["status"] == "fail" for c in criteria.values())
    has_unknown = any(c["status"] == "unknown" for c in criteria.values())

    if has_fail:
        verdict = "ineligible"
        is_eligible = False
    elif has_unknown:
        verdict = "needs_verification"
        is_eligible = False
    else:
        verdict = "eligible"
        is_eligible = True

    return {
        "student_id": req.student_id,
        "scholarship_id": req.scholarship_id,
        "scholarship_name": sc["name"],
        "scholarship_type": sc.get("scholarship_type"),
        "verdict": verdict,
        "is_eligible": is_eligible,
        "criteria": criteria,
        "missing_documents": missing_docs,
        "action_required": "DEMAND_DOCUMENT" if missing_docs else "NONE",
        "rejection_reasons": rejection_reasons
    }


# ============================================================
# APPLICATIONS & AUDIT
# ============================================================

@router.post("/api/applications/draft")
def prepare_application_draft(req: ApplicationDraftRequest):
    conn = get_db_connection()
    app_id = f"APP-{req.student_id}-{req.scholarship_id}"

    conn.execute("""
        INSERT OR REPLACE INTO applications (application_id, student_id, scholarship_id, status, applied_at)
        VALUES (?, ?, ?, ?, ?)
    """, (app_id, req.student_id, req.scholarship_id, "PREPARED", datetime.datetime.now().isoformat()))
    conn.commit()
    conn.close()

    return {
        "application_id": app_id,
        "student_id": req.student_id,
        "scholarship_id": req.scholarship_id,
        "status": "PREPARED",
        "message": "Application draft prepared and ready for governance approval."
    }


@router.post("/api/applications/submit")
def submit_application(req: ApplicationSubmitRequest):
    now_str = datetime.datetime.now(datetime.timezone.utc).isoformat()
    conn = get_db_connection()

    # 1. ArmorIQ Governance Decision check FIRST
    if req.armoriq_decision != "ALLOW":
        conn.execute("""
            INSERT INTO tool_execution_logs 
            (timestamp, action, tool, target_scholarship_id, intent_token, armoriq_decision, executed, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (now_str, "submit_application", "mcp_scholarship_tool", req.scholarship_id, str(req.intent_token or "NONE"), req.armoriq_decision, 0, f"Aborted: ArmorIQ governance decision was {req.armoriq_decision}"))
        conn.commit()
        conn.close()

        raise HTTPException(
            status_code=403,
            detail=f"ArmorIQ Governance Violation: Submission aborted. Decision was {req.armoriq_decision}. Tool execution was BLOCKED and NOT executed."
        )

    # 2. Eligibility gate: Student MUST be eligible
    eligibility = check_eligibility(EligibilityCheckRequest(
        student_id=req.student_id,
        scholarship_id=req.scholarship_id
    ))

    if not eligibility.get("is_eligible") or eligibility.get("verdict") != "eligible":
        reasons = eligibility.get("rejection_reasons", [])
        verdict = eligibility.get("verdict", "needs_verification")
        detail_msg = f"Aborted: Student eligibility verdict is '{verdict}'. Reasons: {reasons}"

        conn.execute("""
            INSERT INTO tool_execution_logs 
            (timestamp, action, tool, target_scholarship_id, intent_token, armoriq_decision, executed, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (now_str, "submit_application", "mcp_scholarship_tool", req.scholarship_id, str(req.intent_token or "NONE"), "BLOCK", 0, detail_msg))
        conn.commit()
        conn.close()

        raise HTTPException(
            status_code=400,
            detail=f"Cannot submit application: eligibility verdict is '{verdict}' (not 'eligible')."
        )

    app_id = req.application_id or f"APP-{req.student_id}-{req.scholarship_id}"
    sc_row = conn.execute(
        "SELECT name, provider, source_url, apply_url, deadline, required_documents_json FROM scholarships WHERE scholarship_id = ?",
        (req.scholarship_id,)
    ).fetchone()
    sc_info = dict(sc_row) if sc_row else {}

    existing_app = conn.execute(
        "SELECT status, intent_token, applied_at FROM applications WHERE application_id = ?",
        (app_id,)
    ).fetchone()
    if existing_app and existing_app["status"] == "SUBMITTED":
        packet = _build_prefill_packet(conn, app_id, req.student_id, req.scholarship_id, existing_app["intent_token"])
        conn.close()
        return {
            "application_id": app_id,
            "status": "SUBMITTED",
            "already_submitted": True,
            "armoriq_decision": "ALLOW",
            "executed": True,
            "scholarship_name": sc_info.get("name"),
            "source_url": sc_info.get("source_url"),
            "apply_url": sc_info.get("apply_url"),
            "prefill_packet": packet,
            "message": "Application was already submitted for this student and scholarship."
        }

    conn.execute("""
        INSERT OR REPLACE INTO applications (application_id, student_id, scholarship_id, status, intent_token, applied_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (app_id, req.student_id, req.scholarship_id, "SUBMITTED", str(req.intent_token or "TOKEN-APPROVED"), now_str))

    conn.execute("""
        INSERT INTO tool_execution_logs 
        (timestamp, action, tool, target_scholarship_id, intent_token, armoriq_decision, executed, detail)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (now_str, "submit_application", "mcp_scholarship_tool", req.scholarship_id, str(req.intent_token or "TOKEN-APPROVED"), "ALLOW", 1, "Application successfully submitted."))
    conn.commit()
    packet = _build_prefill_packet(conn, app_id, req.student_id, req.scholarship_id, str(req.intent_token or "TOKEN-APPROVED"))
    conn.close()

    return {
        "application_id": app_id,
        "status": "SUBMITTED",
        "armoriq_decision": "ALLOW",
        "executed": True,
        "scholarship_name": sc_info.get("name"),
        "source_url": sc_info.get("source_url"),
        "apply_url": sc_info.get("apply_url"),
        "prefill_packet": packet,
        "message": "Application submitted successfully through verified intent token governance."
    }


def _build_prefill_packet(conn, application_id: str, student_id: str, scholarship_id: str, intent_token: Optional[str]) -> Dict[str, Any]:
    st_row = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    sc_row = conn.execute("SELECT * FROM scholarships WHERE scholarship_id = ?", (scholarship_id,)).fetchone()
    app_row = conn.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    doc_rows = conn.execute(
        "SELECT doc_id, doc_type, original_filename, uploaded_at FROM student_documents WHERE student_id = ? ORDER BY uploaded_at DESC",
        (student_id,),
    ).fetchall()

    st_dict = dict(st_row) if st_row else {}
    sc_dict = dict(sc_row) if sc_row else {}
    app_dict = dict(app_row) if app_row else {}
    req_docs = json.loads(sc_dict["required_documents_json"]) if sc_dict.get("required_documents_json") else []
    fallback_docs = json.loads(st_dict["documents_json"]) if st_dict.get("documents_json") else []
    attached = [dict(d) for d in doc_rows] if doc_rows else [
        {"doc_type": "vault_file", "original_filename": f, "uploaded_at": None} for f in fallback_docs
    ]

    return {
        "application_id": application_id,
        "status": app_dict.get("status", "PREPARED"),
        "applied_at": app_dict.get("applied_at"),
        "armoriq_intent_token": intent_token,
        "scholarship": {
            "scholarship_id": scholarship_id,
            "name": sc_dict.get("name"),
            "provider": sc_dict.get("provider"),
            "scholarship_type": sc_dict.get("scholarship_type"),
            "deadline": sc_dict.get("deadline"),
            "amount": sc_dict.get("amount"),
            "source_url": sc_dict.get("source_url"),
            "apply_url": sc_dict.get("apply_url") or sc_dict.get("source_url"),
            "required_documents": req_docs,
        },
        "student_profile": {
            "student_id": student_id,
            "name": st_dict.get("name"),
            "email": st_dict.get("email"),
            "education": st_dict.get("education"),
            "state": st_dict.get("state"),
            "annual_income": st_dict.get("annual_income"),
            "category": st_dict.get("category"),
            "cgpa": st_dict.get("cgpa"),
        },
        "attached_vault_documents": attached,
        "handoff_note": "Use these verified fields and vault checklist to complete identity/OTP/CAPTCHA verification on the official external portal.",
    }


@router.post("/api/eligibility/batch-check")
def batch_check_eligibility(req: BatchEligibilityRequest):
    conn = get_db_connection()
    student = conn.execute("SELECT * FROM students WHERE student_id = ?", (req.student_id,)).fetchone()
    if not student:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Student '{req.student_id}' not found.")

    sch_rows = {}
    if req.scholarship_ids:
        for sid in req.scholarship_ids[:25]:
            row = conn.execute(
                "SELECT scholarship_id, source_url, apply_url, deadline, amount FROM scholarships WHERE scholarship_id = ?",
                (sid,),
            ).fetchone()
            if row:
                sch_rows[sid] = dict(row)
    conn.close()

    comparisons = []
    rank_map = {"eligible": 0, "needs_verification": 1, "ineligible": 2}
    for sid in req.scholarship_ids[:25]:
        if sid not in sch_rows:
            continue
        try:
            ev = check_eligibility(EligibilityCheckRequest(student_id=req.student_id, scholarship_id=sid))
            meta = sch_rows[sid]
            comparisons.append({
                **ev,
                "source_url": meta.get("source_url"),
                "apply_url": meta.get("apply_url"),
                "deadline": meta.get("deadline"),
                "amount": meta.get("amount"),
            })
        except HTTPException:
            continue

    comparisons.sort(key=lambda item: rank_map.get(item.get("verdict", "ineligible"), 3))
    return {"student_id": req.student_id, "comparisons": comparisons}


@router.get("/api/applications/{application_id}/prefill-packet")
def get_application_prefill_packet(application_id: str):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Application not found")
    app_dict = dict(row)
    packet = _build_prefill_packet(
        conn,
        application_id=application_id,
        student_id=app_dict["student_id"],
        scholarship_id=app_dict["scholarship_id"],
        intent_token=app_dict.get("intent_token"),
    )
    conn.close()
    return packet


@router.get("/api/applications")
def list_applications(student_id: Optional[str] = None):
    conn = get_db_connection()
    if student_id:
        rows = conn.execute("""
            SELECT a.*, s.name AS scholarship_name, s.scholarship_type, s.source_url, s.apply_url, s.deadline
            FROM applications a
            LEFT JOIN scholarships s ON a.scholarship_id = s.scholarship_id
            WHERE a.student_id = ?
            ORDER BY a.applied_at DESC
        """, (student_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT a.*, s.name AS scholarship_name, s.scholarship_type, s.source_url, s.apply_url, s.deadline
            FROM applications a
            LEFT JOIN scholarships s ON a.scholarship_id = s.scholarship_id
            ORDER BY a.applied_at DESC
        """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/api/applications/{application_id}")
def get_application_status(application_id: str):
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM applications WHERE application_id = ?", (application_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Application not found")
    return dict(row)


@router.get("/api/audit-logs")
def get_audit_logs():
    conn = get_db_connection()
    rows = conn.execute("SELECT * FROM tool_execution_logs ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/api/proof-of-non-execution")
def get_proof_of_non_execution():
    conn = get_db_connection()
    total_submissions = conn.execute("SELECT COUNT(*) FROM applications WHERE status = 'SUBMITTED'").fetchone()[0]
    blocked_attempts = conn.execute("SELECT COUNT(*) FROM tool_execution_logs WHERE armoriq_decision != 'ALLOW' AND executed = 0").fetchone()[0]
    executed_submissions = conn.execute("SELECT COUNT(*) FROM tool_execution_logs WHERE action = 'submit_application' AND executed = 1").fetchone()[0]
    unauthorized_executions = conn.execute("SELECT COUNT(*) FROM tool_execution_logs WHERE armoriq_decision != 'ALLOW' AND executed = 1").fetchone()[0]
    conn.close()

    return {
        "total_portal_submitted_applications": total_submissions,
        "executed_tool_submissions": executed_submissions,
        "blocked_non_executed_attempts": blocked_attempts,
        "unauthorized_executions": unauthorized_executions,
        "proof_valid": (unauthorized_executions == 0 and total_submissions == executed_submissions)
    }
