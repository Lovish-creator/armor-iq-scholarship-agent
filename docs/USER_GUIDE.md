# ScholarShield User Guide

How to discover real scholarships, verify three-valued eligibility, and apply safely via ArmorIQ governance using the web UI (`http://127.0.0.1:8080/`).

---

## Step 1: Configure Your Student Profile & Document Vault
1. Open the **👤 Profile & Vault** tab (or click the **Guest Student** badge in the top-right header).
2. Enter your real profile information:
   - **Full Name** and **Course / Degree** (for example: `B.Tech Computer Science`, `Medical MBBS`, `B.Com`, `Class 12`).
   - **Home State** (choose your state/UT or `All India`).
   - **Annual Family Income (₹)** (numeric INR value).
   - **CGPA / GPA** *(optional, 10-point scale)* and **Category** (`General`, `OBC`, `SC`, `ST`, `EWS`, `Minority`).
   - Click **Save Profile** (`POST /api/student/register`).
3. Upload real supporting PDF certificates in **Upload Certificate to Vault** (`POST /api/documents/upload`):
   - Supported types: `Income Certificate`, `Aadhaar / Govt ID`, `Domicile Proof`, `Marksheet`, `Bonafide / Admission Proof`, `Caste / Category Certificate`, `Bank Passbook`.
   - Security enforcement: Only `.pdf` files with valid `%PDF-` headers (max 10 MB) are accepted and stored under randomized UUID filenames.
   - If the PDF contains extractable text metadata, **Extracted Document Metadata** appears below so you can explicitly review and click **Confirm & Apply to Profile**—your profile is never silently overwritten.
   - Uploaded documents appear under **Verified Vault Documents** immediately with document type and a **✕** remove control (`DELETE /api/documents/{student_id}/{doc_id}`).

---

## Step 2: Discover Real Scholarships
Open the **🎓 Scholarships** tab:
1. Enter a keyword in the search box (for example: `Tata Pankh`, `AICTE Pragati`, `NSP post matric`, `HDFC Parivartan`).
2. Choose **Scope** (`All Types`, `Government Only`, `Private Only`) and **State**.
3. Click **🔍 Search Live Web** (`GET /api/scholarships/search?refresh=true`).
   - Results come directly from DuckDuckGo web search and Buddy4Study Next.js structured SSR data (`__NEXT_DATA__`), with bot-challenge and non-200 pages filtered out and repeated queries cached for 15 minutes (`LIVE_SEARCH_CACHE_TTL_SECONDS=900`).
   - Every card displays `source_url` (**Official Source ↗**), direct `apply_url` (**Official Apply Portal ↗** when available), verbatim extracted `evidence` quotes, deadlines, verified `No limit` / `No requirement` markers when stated verbatim by the source, and `Unavailable` / `Not stated` wherever omitted.
4. Click **📊 Compare Eligibility** (`POST /api/eligibility/batch-check`) to evaluate and sort all directory schemes at once, or **Check Eligibility** on a single card to inspect the 5-criterion breakdown (`state`, `income`, `field`, `cgpa`, `documents`):
   - **`VERIFIED ELIGIBLE`**: All stated criteria pass (including verified `not_required` clauses) and required documents are in your vault.
   - **`NEEDS VERIFICATION`**: One or more criteria are `null` ("Not stated on source") or omitted from your student profile. Auto-submission stays blocked fail-closed.
   - **`INELIGIBLE`**: At least one requirement fails (state mismatch, income above ceiling, course mismatch, CGPA below cutoff, or missing required PDF).

---

## Step 3: Run the ArmorIQ-Governed Agent & Apply Safely
You can run the agent either from **📊 Dashboard** or by clicking **⚡ Apply Safely (Agent)** directly on any card in **🎓 Scholarships**:

1. Set **Authorized Scope** (`Government Schemes`, `Private / Corporate Grants`, or `All Verified Schemes`) and optional custom instruction on the Dashboard (or click **✏️ Configure**).
2. Click **⚡ Run Safe Scholarship Agent** (`POST /api/agent/run`):
   - **Plan Capture & Token Minting**: Gemini synthesizes reasoning (`gemini-3-flash-preview` / fallback), ArmorIQ Cloud IAP (`ArmorIQ: LIVE` banner at top) captures the execution graph, and mints a short-lived SECP256R1-signed Intent Token with SHA-256 Merkle root.
   - **Live Discovered Candidates Panel**: Shows ranked live schemes with direct **Official Source ↗** and **Apply Portal ↗** links plus **📊 Compare All Eligibility** to inspect `ELIGIBLE` vs. `NEEDS VERIFICATION` vs. `INELIGIBLE` across all candidates before targeting one.
3. **Human Approval Gate (`AWAITING_APPROVAL`)**:
   - When the selected scheme passes all 5 eligibility checks and ArmorIQ allows the step, execution pauses before `submit_application` and displays the **Human Approval Required** banner with the draft ID, Intent Token, and portal links.
   - Click **✓ Approve & Submit Application** (`POST /api/agent/approve`) to submit under verified ArmorIQ Cloud IAP enforcement, or **✕ Cancel** to abort.
   - Once submitted, **📋 Copy Pre-Fill Packet** / **⬇️ Download JSON** (`GET /api/applications/{id}/prefill-packet`) gives you a verified profile & vault checklist alongside **Open Official Apply Portal ↗** (`apply_url`) to finish external OTP/CAPTCHA steps. Submitted receipts also persist under **My Applications & Receipts** in **👤 Profile & Vault**.

---

## Step 4: Inspect Cryptographic Proofs & Audit Trail
- **🛡️ Intent & Policy**: Displays active rules from `policies/armoriq.yaml`, Intent Token ID, Merkle root hash, ECDSA signature, and JSON telemetry.
- **⚡ Agent Stream**: Shows Gemini model used, captured ArmorIQ plan ID, completed vs. blocked step counts, and reasoning notes.
- **📋 Audit Log**: Lists persisted execution & security block events (`ALLOW` / `BLOCK`) from `/api/audit-logs`, with JSON export.
- **🔌 MCP Server**: Displays live JSON-RPC 2.0 `/mcp` endpoint URL and registered FastMCP tools from `/api/mcp/tools`.
