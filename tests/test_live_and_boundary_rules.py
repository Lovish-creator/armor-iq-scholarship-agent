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
