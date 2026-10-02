import os
import re
import json
import uuid
import datetime
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from pypdf import PdfReader

from mock_portal.database import get_db_connection

router = APIRouter()

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB limit


# ============================================================
# REQUEST & RESPONSE MODELS
# ============================================================

class StudentRegisterRequest(BaseModel):
    student_id: Optional[str] = None
    name: str
    education: Optional[str] = None
    state: Optional[str] = None
    annual_income: Optional[int] = None
    category: Optional[str] = None
    cgpa: Optional[float] = None


class EligibilityCheckRequest(BaseModel):
    student_id: str
    scholarship_id: str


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
        (student_id, name, education, state, annual_income, category, cgpa, documents_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        sid,
        req.name,
        req.education,
        req.state,
        req.annual_income,
        req.category,
        req.cgpa,
        json.dumps(docs)
    ))
    conn.commit()
    conn.close()

    return {
        "success": True,
        "student_id": sid,
        "name": req.name,
        "state": req.state,
        "education": req.education,
        "annual_income": req.annual_income,
        "category": req.category,
        "cgpa": req.cgpa,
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
    try:
        reader = PdfReader(file_path)
        for page in reader.pages:
            extracted_text += page.extract_text() or ""
    except Exception as e:
        extracted_text = f"PDF text extraction note: {e}"

    suggested_meta: Dict[str, Any] = {}
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if gemini_key and len(extracted_text.strip()) > 10:
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)
            prompt = (
                f"Extract document metadata for verification. Document type: {doc_type}.\n"
                f"Text:\n{extracted_text[:2500]}\n"
                f"Return JSON with nullable keys: annual_income (int), state (string), cgpa (float)."
            )
            model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={'response_mime_type': 'application/json'}
            )
            if resp.text:
                suggested_meta = json.loads(resp.text)
        except Exception as e:
            suggested_meta = {"note": str(e)}

    conn = get_db_connection()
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
        "stored_name": safe_name,
        "original_filename": orig_filename,
        "doc_type": doc_type,
        "extracted_text_snippet": extracted_text[:300] if extracted_text else "",
        "suggested_profile_updates": suggested_meta,
        "message": f"Document '{orig_filename}' uploaded. Suggestions extracted for confirmation."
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
         source_name, source_url, provider, description, fetched_at, evidence_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        json.dumps(sch.get("evidence")) if sch.get("evidence") is not None else None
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

        if state and item["eligible_states"]:
            if "All India" not in item["eligible_states"] and state not in item["eligible_states"]:
                continue

        results.append(item)
    return results


@router.get("/api/scholarships/search")
def search_scholarships_endpoint(
    type: Optional[str] = "government",
    state: Optional[str] = None,
    field: Optional[str] = None,
    q: Optional[str] = None
):
    from app.tools.live_web_search import LiveWebScholarshipSearchTool
    tool = LiveWebScholarshipSearchTool()
    discovered = tool.search_live_web(
        query=q or "",
        state=state,
        field=field,
        scholarship_type=type or "government"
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
    return item


# ============================================================
# THREE-VALUED ELIGIBILITY VERIFICATION
# ============================================================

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
    elif "All India" in eligible_states or st["state"] in eligible_states:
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

    # 2. Income Verification
    if sc.get("income_limit") is None:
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
        field_match = any(
            f.lower() in st["education"].lower() or st["education"].lower() in f.lower()
            for f in eligible_fields
        )
        if field_match:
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

    # 4. CGPA Verification
    if sc.get("min_cgpa") is None:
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
        norm_student_docs = [d.lower() for d in student_docs]
        for req_doc in required_docs:
            req_clean = req_doc.lower().replace("_", " ").replace(".pdf", "")
            matched = any(req_clean in sd.replace("_", " ") for sd in norm_student_docs)
            if not matched:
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
    conn.close()

    return {
        "application_id": app_id,
        "status": "SUBMITTED",
        "armoriq_decision": "ALLOW",
        "executed": True,
        "message": "Application submitted successfully through verified intent token governance."
    }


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
    conn.close()

    return {
        "total_portal_submitted_applications": total_submissions,
        "executed_tool_submissions": executed_submissions,
        "blocked_non_executed_attempts": blocked_attempts,
        "proof_valid": (total_submissions == executed_submissions)
    }
