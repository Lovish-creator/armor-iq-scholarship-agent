# ScholarShield API Reference Specification

All endpoints are hosted on the primary FastAPI server (Port `8000`).

---

## 1. Health & Runtime Transparency

### `GET /health`
Returns service health and readiness status.
- **Response `200 OK`**:
```json
{
  "status": "ok",
  "service": "scholarshield",
  "armoriq": "live"
}
```

### `GET /api/status`
Exposes the true operational mode of the system. Never fakes active status.
- **Response `200 OK`**:
```json
{
  "status": "ok",
  "environment": "development",
  "armoriq_mode": "live",
  "armoriq_label": "ArmorIQ: LIVE",
  "armoriq_provider": "Official ArmorIQ Cloud IAP",
  "armoriq_real": true,
  "armoriq_configured": true,
  "test_harness": false,
  "gemini_configured": true,
  "gemini_model": "gemini-3.5-flash"
}
```

---

## 2. Scholarship Discovery & Directory

### `GET /api/scholarships`
Queries scholarships from the internal verified database.
- **Parameters**:
  - `scholarship_type` (optional, string): `government` | `private` | `all`
  - `state` (optional, string): Filter by student's home state or `All India`
- **Response `200 OK`**: Array of `ScholarshipItem` objects with provenance fields (`source_name`, `source_url`, `fetched_at`, `evidence`).

### `GET /api/scholarships/search`
Executes real-time live web search using `ddgs` against authorized educational domains (`scholarships.gov.in`, `buddy4study.com`, etc.).
- **Parameters**:
  - `type` (optional, string): `government` | `private` | `all`
  - `state` (optional, string): Target domicile state
  - `field` (optional, string): Target field of study
  - `q` (optional, string): Search query string
- **Response `200 OK`**:
```json
{
  "scholarships": [
    {
      "scholarship_id": "SCH-b38fa12c9a",
      "name": "Live State Scholarship Scheme",
      "scholarship_type": "government",
      "eligible_states": ["Punjab"],
      "eligible_fields": ["Engineering"],
      "income_limit": 500000,
      "min_cgpa": 6.5,
      "amount": 50000,
      "deadline": "2026-11-30",
      "required_documents": ["income_certificate.pdf", "marksheet_12th.pdf"],
      "source_name": "scholarships.punjab.gov.in",
      "source_url": "https://scholarships.punjab.gov.in/scheme/101",
      "apply_url": "https://scholarships.punjab.gov.in/apply",
      "provider": "Punjab Higher Education Dept",
      "fetched_at": "2026-10-02T12:00:00Z",
      "evidence": {
        "raw_quote": "Family income must not exceed INR 5,00,000 per annum"
      }
    }
  ],
  "count": 1,
  "reason": "Live query completed"
}
```

### `GET /api/scholarships/{scholarship_id}`
Returns details for a single scholarship.
- **Errors**: `404 Not Found` if scholarship does not exist. (Zero synthetic fallback creation).

---

## 3. Three-Valued Eligibility Verification

### `POST /api/eligibility/check`
Evaluates student eligibility criteria using three-valued logic (`pass`, `fail`, `unknown`).
- **Request Body**:
```json
{
  "student_id": "stu-12345",
  "scholarship_id": "SCH-b38fa12c9a"
}
```
- **Response `200 OK`**:
```json
{
  "student_id": "stu-12345",
  "scholarship_id": "SCH-b38fa12c9a",
  "scholarship_name": "Live State Scholarship Scheme",
  "is_eligible": true,
  "verdict": "eligible",
  "rejection_reasons": [],
  "criteria": {
    "state": {
      "criterion": "state",
      "status": "pass",
      "reason": "Matches eligible state 'Punjab'",
      "evidence": "Punjab Domicile required"
    },
    "income": {
      "criterion": "income",
      "status": "pass",
      "reason": "Income ₹4,50,000 <= limit ₹8,00,000",
      "evidence": "Income limit: 800000"
    },
    "cgpa": {
      "criterion": "cgpa",
      "status": "pass",
      "reason": "CGPA 8.5 >= minimum 6.5",
      "evidence": "Minimum 65% or 6.5 CGPA"
    },
    "field": {
      "criterion": "field",
      "status": "pass",
      "reason": "Field 'Engineering' matches approved fields",
      "evidence": "Engineering / Technology"
    },
    "documents": {
      "criterion": "documents",
      "status": "pass",
      "reason": "All required documents present in student vault",
      "evidence": null
    }
  },
  "action_required": "NONE"
}
```
- If incomplete source data or missing documents exist, `verdict` evaluates to `"needs_verification"` or `"ineligible"` and `is_eligible` evaluates to `false`.

---

## 4. Student Profile & Document Vault

### `POST /api/student/register`
Creates or updates a verified student profile.
- **Request Body**:
```json
{
  "student_id": "stu-12345",
  "name": "Ananya Verma",
  "education": "B.Tech Computer Science",
  "state": "Punjab",
  "annual_income": 350000,
  "category": "General",
  "cgpa": 8.5
}
```

### `POST /api/documents/upload`
Uploads and parses a verified certificate (Multipart Form).
- **Form Data**:
  - `file`: PDF file (`.pdf` only; checked for `%PDF-` magic bytes header; max 10MB)
  - `doc_type`: e.g. `income_certificate`, `domicile_proof`, `marksheet_12th`
  - `student_id`: Target student ID
- **Security**: Filename randomized to UUID to prevent path traversal; OCR extracts suggested profile updates returned for explicit user confirmation without auto-overwriting.

---

## 5. Agent Workflow & Governance

### `POST /api/agent/run`
Executes autonomous agent planning and tool execution under ArmorIQ policy governance.
- **Request Body**:
```json
{
  "student_id": "stu-12345",
  "student_name": "Ananya Verma",
  "raw_prompt": "Find government engineering scholarships in Punjab I am eligible for and apply.",
  "scholarship_type": "government",
  "target_state": "Punjab",
  "target_field": "Engineering",
  "annual_income": 350000,
  "simulate_out_of_scope_violation": false,
  "simulate_missing_document": false
}
```
- **Response `200 OK`**:
  - Pauses before final submission and returns `status: "AWAITING_APPROVAL"` with draft details.
  - Returns `status: "BLOCKED"` if out-of-scope tool invocation is intercepted by ArmorIQ.

### `POST /api/eligibility/batch-check`
Evaluates multiple scholarships concurrently for a student and returns comparisons ordered `eligible` -> `needs_verification` -> `ineligible`.
- **Request Body**: `{ "student_id": "stu-12345", "scholarship_ids": ["SCH-1", "SCH-2"] }`

### `GET /api/documents/{student_id}` & `DELETE /api/documents/{student_id}/{doc_id}`
Lists persisted PDF vault entries (`student_documents`) or deletes a specific uploaded document from DB and disk.

### `GET /api/applications/{application_id}/prefill-packet`
Returns the verified external portal handoff packet (`scholarship` URLs/`apply_url`, verified `student_profile`, `attached_vault_documents`, and `armoriq_intent_token`) for completing external OTP/CAPTCHA submission.

### `POST /api/agent/approve`
Explicit human-in-the-loop authorization to submit a drafted scholarship application.
- **Request Body**:
```json
{
  "student_id": "stu-12345",
  "scholarship_id": "SCH-b38fa12c9a",
  "application_id": "APP-stu-12345-SCH-b38fa12c9a",
  "intent_token": "armoriq_token_string"
}
```
- **Response `200 OK`**: Application submitted with confirmation receipt and `prefill_packet`.

---

## 6. Audit & Introspection

### `GET /api/audit-logs`
Returns chronological audit records of all FastMCP tool executions, decisions (`ALLOW` / `BLOCK`), and security events.

### `GET /api/policy`
Returns active ArmorIQ and OPA zero-trust policy declarations.

### `GET /api/mcp/tools`
Returns the list of registered FastMCP tools (`search_scholarships`, `check_eligibility`, `prepare_application`, `submit_application`).
