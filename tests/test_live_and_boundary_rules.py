import io
import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from mock_portal.database import get_db_connection
from app.tools.live_web_search import LiveWebScholarshipSearchTool
from mock_portal.routes import EligibilityCheckRequest, check_eligibility, ApplicationSubmitRequest, submit_application

client = TestClient(app)


def test_unknown_scholarship_returns_404():
    """Rule: Unknown scholarship returns 404 without auto-inserting records."""
    resp = client.get("/api/scholarships/SCH-NONEXISTENT-999")
    assert resp.status_code == 404

    # Direct eligibility check on non-existent scholarship also returns 404
    req = EligibilityCheckRequest(student_id="student-demo-001", scholarship_id="SCH-NONEXISTENT-999")
    with pytest.raises(Exception) as exc:
        check_eligibility(req)
    assert "404" in str(exc.value)

    # Verify database was NOT polluted
    conn = get_db_connection()
    row = conn.execute("SELECT * FROM scholarships WHERE scholarship_id = ?", ("SCH-NONEXISTENT-999",)).fetchone()
    conn.close()
    assert row is None


def test_null_criteria_evaluates_to_needs_verification_and_blocks_submit():
    """Rule: Incomplete/null criteria yield needs_verification and block application submit."""
    # Seed a scholarship with missing/null criteria
    conn = get_db_connection()
    conn.execute("""
        INSERT OR REPLACE INTO scholarships 
        (scholarship_id, name, scholarship_type, eligible_states_json, eligible_fields_json,
         income_limit, min_cgpa, amount, deadline, required_documents_json, source_name, source_url)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        "SCH-TEST-NULL-01",
        "Test Scheme With Null Criteria",
        "government",
        None,
        None,
        None,
        None,
        50000,
        "2026-12-31",
        None,
        "Test Portal",
        "https://example.gov.in"
    ))
    conn.commit()
    conn.close()

    req = EligibilityCheckRequest(student_id="student-demo-001", scholarship_id="SCH-TEST-NULL-01")
    res = check_eligibility(req)
    assert res["verdict"] == "needs_verification"
    assert res["is_eligible"] is False

    # Submission MUST fail closed because verdict is needs_verification, not eligible
    sub_req = ApplicationSubmitRequest(
        application_id="APP-DRAFT-123",
        student_id="student-demo-001",
        scholarship_id="SCH-TEST-NULL-01",
        intent_token="demo-token",
        armoriq_decision="ALLOW"
    )
    with pytest.raises(Exception) as exc:
        submit_application(sub_req)
    assert "cannot be submitted" in str(exc.value).lower() or "400" in str(exc.value)


def test_evidence_quote_verification_drops_unsubstantiated_fields():
    """Rule: Scraped field without matching verbatim evidence quote is dropped."""
    tool = LiveWebScholarshipSearchTool()
    page_text = "This scholarship provides INR 50000 for undergraduate engineering students in Punjab."

    # Valid quote in page text -> preserved
    valid_res = tool.verify_field_evidence(
        field_value="Punjab",
        evidence_quote="undergraduate engineering students in Punjab",
        page_text=page_text
    )
    assert valid_res["verified"] is True
    assert valid_res["value"] == "Punjab"

    # Fabricated / hallucinated quote not in page text -> dropped
    invalid_res = tool.verify_field_evidence(
        field_value="Maharashtra",
        evidence_quote="available exclusively to students of Maharashtra",
        page_text=page_text
    )
    assert invalid_res["verified"] is False
    assert invalid_res["value"] is None


def test_all_frontend_endpoints_exist_and_respond():
    """Verify all real API routes wired to frontend exist and return expected schemas."""
    # 1. Status
    r_status = client.get("/api/status")
    assert r_status.status_code == 200
    assert "armoriq_mode" in r_status.json()

    # 2. Scholarships
    r_sch = client.get("/api/scholarships")
    assert r_sch.status_code == 200
    assert isinstance(r_sch.json(), list)

    # 3. Scholarships Search
    r_search = client.get("/api/scholarships/search?type=government&state=Punjab")
    assert r_search.status_code == 200
    assert "results" in r_search.json()

    # 4. Eligibility Check
    r_elig = client.post("/api/eligibility/check", json={
        "student_id": "student-demo-001",
        "scholarship_id": "SCH-GOV-PB-01"
    })
    assert r_elig.status_code == 200
    assert "verdict" in r_elig.json()
    assert "criteria" in r_elig.json()

    # 5. Draft Application
    r_draft = client.post("/api/applications/draft", json={
        "student_id": "student-demo-001",
        "scholarship_id": "SCH-GOV-PB-01"
    })
    assert r_draft.status_code == 200
    assert "application_id" in r_draft.json()

    # 6. Student Register
    r_reg = client.post("/api/student/register", json={
        "student_id": "test-student-unique-123",
        "name": "Integration Student",
        "education": "Engineering",
        "state": "Punjab",
        "annual_income": 350000
    })
    assert r_reg.status_code == 200
    assert r_reg.json()["success"] is True

    # 7. Audit Logs
    r_audit = client.get("/api/audit-logs")
    assert r_audit.status_code == 200
    assert isinstance(r_audit.json(), (list, dict))

    # 8. Policy
    r_policy = client.get("/api/policy")
    assert r_policy.status_code == 200
    assert "intent" in r_policy.json()

    # 9. MCP Tools
    r_mcp = client.get("/api/mcp/tools")
    assert r_mcp.status_code == 200
    assert "tools" in r_mcp.json()


def test_document_upload_security_and_path_traversal():
    """Verify upload checks PDF magic bytes and prevents path traversal."""
    # 1. Non-PDF rejected
    bad_ext_file = ("script.exe", b"%PDF-1.4\nMalicious content", "application/octet-stream")
    r_bad_ext = client.post(
        "/api/documents/upload",
        data={"student_id": "student-demo-001", "doc_type": "income_certificate"},
        files={"file": bad_ext_file}
    )
    assert r_bad_ext.status_code == 400
    assert "Only PDF files" in r_bad_ext.json()["detail"]

    # 2. PDF without magic bytes header rejected
    fake_pdf = ("fake.pdf", b"NOT A REAL PDF HEADER", "application/pdf")
    r_fake_pdf = client.post(
        "/api/documents/upload",
        data={"student_id": "student-demo-001", "doc_type": "income_certificate"},
        files={"file": fake_pdf}
    )
    assert r_fake_pdf.status_code == 400
    assert "Missing %PDF-" in r_fake_pdf.json()["detail"]

    # 3. Path traversal filename is safely randomized to UUID
    valid_pdf_content = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
    traversal_file = ("../../../../evil_passwords.pdf", valid_pdf_content, "application/pdf")
    r_traversal = client.post(
        "/api/documents/upload",
        data={"student_id": "student-demo-001", "doc_type": "income_certificate"},
        files={"file": traversal_file}
    )
    assert r_traversal.status_code == 200
    uploaded_name = r_traversal.json()["stored_name"]
    # File name on disk must be a safe UUID, not '../../../../evil_passwords.pdf'
    assert "/" not in uploaded_name
    assert "\\" not in uploaded_name
    assert uploaded_name.endswith(".pdf")


def test_armoriq_intent_scope_allows_private_when_requested_and_blocks_drift(monkeypatch):
    """Verify ArmorIQ respects user's private/all scope while still blocking private drift under govt plans."""
    from app.armoriq.client import ArmorIQWrapperClient

    monkeypatch.setenv("ARMORIQ_MODE", "demo")
    wrapper = ArmorIQWrapperClient()
    wrapper.demo_mode = True

    # Case 1: User requested 'private' -> private scholarship allowed
    prv_plan = wrapper.capture_plan(
        llm="gemini-3.5-flash",
        prompt="Apply for private STEM scholarships in India",
        plan={
            "goal": "Apply for private scholarship",
            "constraints": {"scholarship_type": "private", "target_state": "Punjab"},
            "steps": [{"action": "submit_application", "tool": "scholarship", "inputs": {"scholarship_type": "private", "state": "Punjab"}}],
        },
    )
    prv_tok = wrapper.get_intent_token(prv_plan, validity_seconds=120)
    res_allow = wrapper.invoke(
        mcp="scholarship",
        action="submit_application",
        intent_token=prv_tok,
        params={"student_id": "stu-test", "scholarship_id": "SCH-PRV-TEST", "scholarship_type": "private", "state": "All India"},
    )
    assert res_allow["decision"] == "ALLOW"

    # Case 2: User requested 'government' -> private scholarship drift MUST BLOCK
    gov_plan = wrapper.capture_plan(
        llm="gemini-3.5-flash",
        prompt="Apply only for government scholarships in Punjab",
        plan={
            "goal": "Apply for government scholarship",
            "constraints": {"scholarship_type": "government", "target_state": "Punjab"},
            "steps": [{"action": "submit_application", "tool": "scholarship", "inputs": {"scholarship_type": "government", "state": "Punjab"}}],
        },
    )
    gov_tok = wrapper.get_intent_token(gov_plan, validity_seconds=120)
    res_block = wrapper.invoke(
        mcp="scholarship",
        action="submit_application",
        intent_token=gov_tok,
        params={"student_id": "stu-test", "scholarship_id": "SCH-PRV-GLOBAL-03", "scholarship_type": "private", "state": "All India"},
    )
    assert res_block["decision"] == "BLOCK"


def test_live_web_next_data_and_percentage_extraction(monkeypatch):
    """Verify Buddy4Study __NEXT_DATA__ structured extractor and percentage->CGPA regex keep verbatim evidence."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    tool = LiveWebScholarshipSearchTool()

    sample_text = (
        "Applicants must have secured minimum 65% marks in Class 12 and "
        "annual family income must not exceed Rs. 3,00,000 from all sources. Apply before 31-12-2026."
    )
    parsed = tool._regex_extract_with_evidence(
        text=sample_text,
        title="Merit Engineering Scholarship 2026",
        inferred_type="government",
        state="Punjab",
        field="Engineering",
    )
    assert parsed["income_limit"] == 300000
    assert parsed["min_cgpa"] == 6.5
    assert parsed["deadline"] == "2026-12-31"
    assert "65%" in (parsed["evidence"].get("min_cgpa") or "")

    next_payload = json.dumps({
        "props": {
            "pageProps": {
                "scholarship": {
                    "brandPage": {
                        "name": "HDFC Bank Parivartan",
                        "scholarships": [
                            {
                                "scholarshipId": 999001,
                                "title": "HDFC Bank Parivartan ECSS Programme 2026",
                                "slug": "hdfc-bank-parivartan-ecss-programme-2026",
                                "scholarshipType": "Private",
                                "deadline": "2027-03-31",
                                "benefits": "<p>INR 50,000 per annum scholarship assistance</p>",
                                "eligibility": "<p>Students pursuing B.Tech or Undergraduate courses across India with annual family income less than or equal to INR 2,50,000 and at least 55% marks.</p>",
                                "requiredDocument": "<ul><li>Aadhaar Card</li><li>Income Certificate</li><li>Previous Year Marksheet</li></ul>",
                                "applyLink": "https://www.buddy4study.com/application/HDFC99/instruction",
                            }
                        ],
                    }
                }
            }
        }
    })
    items = tool._extract_from_buddy4study_next_data(
        raw_json=next_payload,
        source_url="https://www.buddy4study.com/page/hdfc-parivartan",
        now_iso="2026-12-07T00:00:00Z",
        state=None,
        field="Engineering",
    )
    assert len(items) == 1
    item = items[0]
    assert item["scholarship_type"] == "private"
    assert item["income_limit"] == 250000
    assert item["deadline"] == "2027-03-31"
    assert item["apply_url"] == "https://www.buddy4study.com/application/HDFC99/instruction"
    assert item["amount"] == 50000
    assert item["required_documents"] == ["Aadhaar Card", "Income Certificate", "Previous Year Marksheet"]


def test_smart_field_and_document_category_matching():
    """Verify real-world academic field synonyms and canonical Indian doc matching while failing closed on mismatches."""
    from mock_portal.routes import persist_scholarship_record

    persist_scholarship_record({
        "scholarship_id": "SCH-TEST-SYN-01",
        "name": "Real Category Engineering Aid 2026",
        "scholarship_type": "government",
        "provider": "Dept of Higher Education",
        "eligible_states": ["All India"],
        "eligible_fields": ["Engineering", "B.Tech"],
        "income_limit": 500000,
        "min_cgpa": 6.5,
        "amount": 40000,
        "deadline": "2027-01-31",
        "required_documents": ["Aadhaar Card", "Income Certificate", "Class 12 Marksheet"],
        "source_name": "scholarships.gov.in",
        "source_url": "https://scholarships.gov.in/test-syn",
        "fetched_at": "2026-12-07T00:00:00Z",
        "evidence": {"raw_quote": "For Engineering/B.Tech students."},
    })

    # Matching Computer Science student with synonym doc filenames
    r_ok_stu = client.post("/api/student/register", json={
        "student_id": "stu-syn-ok",
        "name": "Meera Nair",
        "education": "Computer Science",
        "state": "Kerala",
        "annual_income": 280000,
        "cgpa": 8.1,
    })
    assert r_ok_stu.status_code == 200
    conn = get_db_connection()
    conn.execute(
        "UPDATE students SET documents_json = ? WHERE student_id = ?",
        (json.dumps(["my_aadhar_card.pdf", "family_income_proof.pdf", "12th_marksheet_2025.pdf"]), "stu-syn-ok"),
    )
    conn.commit()
    conn.close()

    res_elig = check_eligibility(EligibilityCheckRequest(student_id="stu-syn-ok", scholarship_id="SCH-TEST-SYN-01"))
    assert res_elig["verdict"] == "eligible"
    assert res_elig["is_eligible"] is True

    # Non-matching Medical student with missing docs MUST fail closed
    client.post("/api/student/register", json={
        "student_id": "stu-syn-fail",
        "name": "Arjun Rao",
        "education": "Medical MBBS",
        "state": "Kerala",
        "annual_income": 280000,
        "cgpa": 8.1,
    })
    res_inelig = check_eligibility(EligibilityCheckRequest(student_id="stu-syn-fail", scholarship_id="SCH-TEST-SYN-01"))
    assert res_inelig["verdict"] == "ineligible"
    assert res_inelig["is_eligible"] is False
    assert res_inelig["criteria"]["field"]["status"] == "fail"
    assert res_inelig["criteria"]["documents"]["status"] == "fail"


def test_mcp_jsonrpc_enforces_armoriq_and_lists_tools():
    """Verify unified /mcp JSON-RPC endpoint lists tools and blocks submit_application without valid ArmorIQ token."""
    r_list = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert r_list.status_code == 200
    tools_list = r_list.json()["result"]["tools"]
    assert any(t["name"] == "submit_application" for t in tools_list)

    r_call = client.post("/mcp", json={
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "scholarship.submit_application",
            "arguments": {
                "student_id": "student-demo-001",
                "scholarship_id": "SCH-GOV-PB-01",
                "intent_token": "forged-token-999",
            },
        },
    })
    assert r_call.status_code == 200
    assert r_call.json()["result"]["isError"] is True


def test_not_required_criteria_flags_pass_while_unknown_still_blocks():
    """Verify explicit source quotes for no-income/no-cgpa pass eligibility while omitted fields remain unknown."""
    from mock_portal.routes import persist_scholarship_record

    tool = LiveWebScholarshipSearchTool()
    open_text = (
        "Open to Engineering students across India with no family income limit and "
        "no minimum marks requirement. Upload Aadhaar Card."
    )
    extracted = tool._regex_extract_with_evidence(
        text=open_text,
        title="Open Engineering Aid 2026",
        inferred_type="government",
        state=None,
        field="Engineering",
    )
    assert extracted["criteria_flags"]["income_limit"] == "not_required"
    assert extracted["criteria_flags"]["min_cgpa"] == "not_required"
    assert extracted["eligible_states"] == ["All India"]

    persist_scholarship_record({
        "scholarship_id": "SCH-NOTREQ-01",
        "name": "Open Engineering Merit-Free Grant",
        "scholarship_type": "government",
        "eligible_states": extracted["eligible_states"],
        "eligible_fields": ["Engineering"],
        "income_limit": None,
        "min_cgpa": None,
        "required_documents": ["Aadhaar Card"],
        "source_name": "scholarships.gov.in",
        "source_url": "https://scholarships.gov.in/open-grant",
        "fetched_at": "2026-12-07T00:00:00Z",
        "evidence": extracted["evidence"],
        "criteria_flags": extracted["criteria_flags"],
    })

    client.post("/api/student/register", json={
        "student_id": "stu-notreq-01",
        "name": "Rohan Kulkarni",
        "education": "B.Tech CSE",
        "state": "Maharashtra",
        "annual_income": 900000,
    })
    conn = get_db_connection()
    conn.execute("UPDATE students SET documents_json = ? WHERE student_id = ?", (json.dumps(["aadhaar_card.pdf"]), "stu-notreq-01"))
    conn.commit()
    conn.close()

    res = check_eligibility(EligibilityCheckRequest(student_id="stu-notreq-01", scholarship_id="SCH-NOTREQ-01"))
    assert res["verdict"] == "eligible"
    assert res["criteria"]["income"]["status"] == "pass"
    assert res["criteria"]["cgpa"]["status"] == "pass"


def test_batch_eligibility_vault_crud_and_prefill_packet():
    """Verify batch eligibility comparison sorting, vault list/delete lifecycle, and portal prefill packet."""
    sid = "stu-vault-crud-01"
    client.post("/api/student/register", json={
        "student_id": sid,
        "name": "Neha Patel",
        "email": "neha@college.edu.in",
        "education": "B.Tech Computer Science",
        "state": "Punjab",
        "annual_income": 250000,
        "cgpa": 8.8,
        "category": "General",
    })

    # Upload 2 valid PDFs via vault
    valid_pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
    u1 = client.post(
        "/api/documents/upload",
        data={"student_id": sid, "doc_type": "income_certificate"},
        files={"file": ("income_cert.pdf", valid_pdf, "application/pdf")},
    )
    assert u1.status_code == 200
    doc1_id = u1.json()["doc_id"]

    u2 = client.post(
        "/api/documents/upload",
        data={"student_id": sid, "doc_type": "marksheet_12th"},
        files={"file": ("12th_marks.pdf", valid_pdf, "application/pdf")},
    )
    assert u2.status_code == 200

    # List vault documents
    v_list = client.get(f"/api/documents/{sid}")
    assert v_list.status_code == 200
    assert len(v_list.json()["documents"]) >= 2

    # Delete first document cleanly
    d_res = client.delete(f"/api/documents/{sid}/{doc1_id}")
    assert d_res.status_code == 200
    assert d_res.json()["success"] is True

    v_after = client.get(f"/api/documents/{sid}").json()["documents"]
    assert all(d["doc_id"] != doc1_id for d in v_after)

    # Re-upload income & domicile + check batch comparison and prefill packet
    from mock_portal.routes import persist_scholarship_record
    persist_scholarship_record({
        "scholarship_id": "SCH-BATCH-STATE-FAIL",
        "name": "Karnataka State Engineering Aid",
        "scholarship_type": "government",
        "eligible_states": ["Karnataka"],
        "eligible_fields": ["Engineering"],
        "income_limit": 500000,
        "min_cgpa": 6.0,
        "required_documents": ["Income Certificate"],
        "source_name": "scholarships.gov.in",
        "source_url": "https://scholarships.gov.in/ka-aid",
        "fetched_at": "2026-12-07T00:00:00Z",
        "evidence": {"raw_quote": "For Karnataka domicile students."},
    })
    for fn, dt in [("income_certificate.pdf", "income_certificate"), ("domicile_proof.pdf", "domicile_proof"), ("bonafide_certificate.pdf", "bonafide_certificate")]:
        client.post("/api/documents/upload", data={"student_id": sid, "doc_type": dt}, files={"file": (fn, valid_pdf, "application/pdf")})

    batch_r = client.post("/api/eligibility/batch-check", json={
        "student_id": sid,
        "scholarship_ids": ["SCH-BATCH-STATE-FAIL", "SCH-GOV-PB-01"],
    })
    assert batch_r.status_code == 200
    comps = batch_r.json()["comparisons"]
    assert len(comps) == 2
    assert comps[0]["scholarship_id"] == "SCH-GOV-PB-01"
    assert comps[0]["verdict"] == "eligible"
    assert comps[1]["scholarship_id"] == "SCH-BATCH-STATE-FAIL"
    assert comps[1]["verdict"] == "ineligible"

    sub_r = submit_application(ApplicationSubmitRequest(
        application_id=f"APP-{sid}-SCH-GOV-PB-01",
        student_id=sid,
        scholarship_id="SCH-GOV-PB-01",
        intent_token="tok-test-prefill",
        armoriq_decision="ALLOW",
    ))
    assert sub_r["status"] == "SUBMITTED"
    assert sub_r["prefill_packet"]["student_profile"]["email"] == "neha@college.edu.in"

    pkt_r = client.get(f"/api/applications/APP-{sid}-SCH-GOV-PB-01/prefill-packet")
    assert pkt_r.status_code == 200
    assert pkt_r.json()["scholarship"]["scholarship_id"] == "SCH-GOV-PB-01"
    assert len(pkt_r.json()["attached_vault_documents"]) >= 1


def test_live_search_short_ttl_cache(monkeypatch):
    """Verify LiveWebScholarshipSearchTool caches non-empty results cleanly and respects force_refresh."""
    import app.tools.live_web_search as lws_mod

    monkeypatch.setenv("LIVE_SEARCH_CACHE_TTL_SECONDS", "900")
    calls = {"count": 0}

    class _FakeDDGS:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def text(self, q, region="in-en", max_results=4):
            calls["count"] += 1
            return [{"href": "https://scholarships.gov.in/fake-cache-page", "title": "Cached Scheme", "body": "Engineering scholarship India"}]

    def _fake_extract(self, url, fallback_title, snippet, expected_type, state, field, allow_llm=True):
        return [{
            "scholarship_id": "SCH-CACHE-01",
            "name": "Cached Engineering Grant",
            "scholarship_type": "government",
            "eligible_states": ["All India"],
            "source_name": "scholarships.gov.in",
            "source_url": url,
            "fetched_at": "2026-12-07T00:00:00Z",
            "evidence": {},
            "criteria_flags": {},
        }]

    monkeypatch.setattr(lws_mod, "DDGS", _FakeDDGS)
    monkeypatch.setattr(LiveWebScholarshipSearchTool, "_fetch_and_extract_page_items", _fake_extract)

    tool = LiveWebScholarshipSearchTool()
    first = tool.search_live_web(query="unique-cache-query-123", scholarship_type="government")
    assert len(first) == 1
    first_calls = calls["count"]
    assert first_calls >= 1

    second = tool.search_live_web(query="unique-cache-query-123", scholarship_type="government")
    assert len(second) == 1
    assert tool.last_reason == "cache_hit"
    assert calls["count"] == first_calls

    third = tool.search_live_web(query="unique-cache-query-123", scholarship_type="government", force_refresh=True)
    assert len(third) == 1
    assert calls["count"] > first_calls
