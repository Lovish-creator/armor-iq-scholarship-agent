# ScholarShield — Intent-Governed Autonomous Scholarship Application Agent

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Zop.dev%20Cloud-success?style=for-the-badge&logo=fastapi)](https://scholar-shield.zopcloud.zop.dev)
[![ArmorIQ Track](https://img.shields.io/badge/Track-ArmorIQ%20Intent%20Assurance-blue?style=for-the-badge&logo=shield)](https://armoriq.ai)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.14-blue.svg?style=for-the-badge&logo=python)](https://python.org)
[![FastMCP](https://img.shields.io/badge/Protocol-FastMCP%20%2F%20MCP-orange?style=for-the-badge)](https://modelcontextprotocol.io)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](LICENSE)

> **Automate India Hackathon — ArmorIQ Track Submission**  
> *Core Engineering Principle: AI should be autonomous in execution, but not autonomous in authority.*

---

## 🌐 Live Cloud Deployment

| Resource | URL |
| :--- | :--- |
| **Live Web Dashboard** | **[https://scholar-shield.zopcloud.zop.dev](https://scholar-shield.zopcloud.zop.dev)** |
| **API Health Endpoint** | `https://scholar-shield.zopcloud.zop.dev/health` |
| **Proof of Non-Execution API** | `https://scholar-shield.zopcloud.zop.dev/api/proof-of-non-execution` |
| **Audit Logs Stream** | `https://scholar-shield.zopcloud.zop.dev/api/audit-logs` |
| **User Guide** | [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) |
| **ZopCloud Deployment Guide** | [`docs/ZOPCLOUD_DEPLOYMENT.md`](docs/ZOPCLOUD_DEPLOYMENT.md) |
| **Submission Dossier** | [`docs/SUBMISSION.md`](docs/SUBMISSION.md) |
| **Changelog** | [`CHANGELOG.md`](CHANGELOG.md) |

---

## 📌 Executive Summary

**ScholarShield** is an intent-governed autonomous scholarship discovery and application agent. It automates scholarship discovery, eligibility verification, document drafting, and application submission across government and institutional portals.

While state-of-the-art LLMs can reason and plan, **unconstrained AI autonomy leads to an authority crisis**: an agent given permission to *"apply for government engineering scholarships in Punjab"* might independently decide to apply for an unauthorized private grant, or share sensitive student PII with out-of-scope portals.

ScholarShield solves this by embedding the **ArmorIQ Intent Assurance Platform (IAP)** and **FastMCP tool boundaries** directly into the agent's execution path. Before any consequential mutation or form submission occurs, ArmorIQ cryptographically validates intent tokens, deterministically enforcing user constraints and providing **mathematical Proof of Non-Execution** when out-of-scope actions are attempted.

---

## 🎯 The Authority Crisis in Autonomous AI

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           THE AUTHORITY CRISIS                              │
│                                                                             │
│  User Intent: "Find & apply for government scholarships in Punjab"           │
│                                                                             │
│  Traditional Agent:  "I found a private loan/grant with higher aid.        │
│                      Applying now to maximize student funding..."          │
│                      ❌ UNAUTHORIZED MUTATION / DATA EXFILTRATION           │
│                                                                             │
│  ScholarShield:      "ArmorIQ IAP Interception: Target SCH-PRV violates     │
│                      scope (scholarship_type: government).                 │
│                      Action BLOCKED. Tool non-execution guaranteed (0)."    │
│                      ✅ CRYPTOGRAPHIC INTENT BOUNDARY PRESERVED             │
└─────────────────────────────────────────────────────────────────────────────┘
```

Agents can reason freely, but **they cannot manufacture authority**. ScholarShield decouples execution autonomy from authority governance.

---

## 🛡️ High-Level System Architecture & Multi-Source Engine

ScholarShield decouples data discovery from authority governance using a clean **Multi-Source Scholarship Engine** connected to ArmorIQ:

```mermaid
flowchart TD
    classDef client fill:#1e293b,stroke:#38bdf8,stroke-width:2px,color:#fff;
    classDef armoriq fill:#0f172a,stroke:#a855f7,stroke-width:2px,color:#fff;
    classDef source fill:#1e1b4b,stroke:#818cf8,stroke-width:2px,color:#fff;
    classDef mcp fill:#1e1b4b,stroke:#6366f1,stroke-width:2px,color:#fff;
    classDef db fill:#064e3b,stroke:#10b981,stroke-width:2px,color:#fff;
    classDef block fill:#450a0a,stroke:#ef4444,stroke-width:2px,color:#fff;

    A["👤 Student Intent Input<br/>Prompt + Constraints"]:::client --> B["🤖 AI Agent Orchestrator"]:::client
    
    subgraph MultiSource["🌐 Multi-Source Scholarship Engine (BaseScholarshipSource)"]
        S1["🏛️ National & State Portals<br/>(NSP, Punjab, Delhi)"]:::source
        S2["🏷️ Buddy4Study Adapter<br/>(Tata, Kotak, Reliance, HDFC)"]:::source
        S3["🔍 Live Web Discovery Tool<br/>(DuckDuckGo / Open Feeds)"]:::source
    end

    B --> MultiSource
    MultiSource -->|"Normalized ScholarshipItem"| D["📋 Deterministic Planner<br/>(Google Gemini Multi-Model Fallback)"]:::client
    
    D -->|"1. capture_plan(llm, prompt, plan)"| E["🛡️ ArmorIQ Intent Engine (IAP)"]:::armoriq
    E -->|"2. get_intent_token(validity=300s)"| F["🔑 Signed Intent Token<br/>(NIST P-256 SECP256R1)"]:::armoriq
    F --> B

    B -->|"3. invoke(mcp, action, token, params)"| G{"🛡️ ArmorIQ Governance Check"}:::armoriq

    G -->|"✅ ALLOW: Scope Matches"| H["⚡ FastMCP Tool Layer<br/>(submit_application)"]:::mcp
    G -->|"❌ BLOCK: Intent Mismatch"| I["🚨 Intent Mismatch Exception<br/>(Fail-Closed Security Event)"]:::block

    H -->|"4. Execute Mutation"| J["🏛️ Scholarship Portal API"]:::db
    J -->|"Write Record"| K[("💾 SQLite Database<br/>applications (Status: SUBMITTED)")]:::db

    I -->|"5. Zero Mutation"| L["🔒 Proof of Non-Execution<br/>tool_execution_logs (executed: 0)"]:::block
```

### 🏷️ Buddy4Study Integration & Source Attribution
- **Replaceable Adapter Architecture**: Built on `BaseScholarshipSource`, allowing dynamic registration of scholarship portals without modifying core agent or security logic.
- **Buddy4Study Adapter (`Buddy4StudySource`)**: Queries live Buddy4Study web pages (`__NEXT_DATA__` SSR structured schemes + `ddgs` search) with normalized eligibility parameters, direct `apply_url` portal links, verbatim evidence quotes, and transparent source attribution (`source_name: "Buddy4Study"`, `source_url: "https://www.buddy4study.com/..."`). Built-in test catalogues are used solely inside isolated unit tests.
- **Strict ArmorIQ Policy Enforcement**: Buddy4Study data streams through the same rigorous Intent Assurance Platform. If a student's declared intent specifies `government`, ArmorIQ intercepts and rejects any private Buddy4Study submission attempt before execution.

---

## 🔄 The 13-Stage Autonomous Workflow

ScholarShield operates across a resilient 13-stage pipeline that ensures intent integrity from initial prompt parsing to final verification:

```
[ Stage 01: Student Intent Intake ]
                 │
[ Stage 02: Dynamic Web Discovery ]
                 │
[ Stage 03: Opportunity Candidate Selection ]
                 │
[ Stage 04: Structured Execution Planning ]
                 │
[ Stage 05: ArmorIQ IAP Plan Capture ]
                 │
[ Stage 06: Cryptographic Token Minting ]
                 │
[ Stage 07: Governed Execution Phase ]
                 │
[ Stage 08: FastMCP Discovery Execution ]
                 │
[ Stage 09: Multi-Factor Eligibility Check ]
                 │
[ Stage 10: Application Package Drafting ]
                 │
[ Stage 11: ArmorIQ Governance Gate ]
         ┌───────┴───────┐
   (Scope Valid)   (Scope Drift / Attack)
         ▼               ▼
[ Stage 12: Consequential ] [ Stage 13: Proof of   ]
[ FastMCP Submission     ] [ Non-Execution Audit ]
```

### Workflow Stage Breakdown:
1. **Student Intent Intake**: Student provides natural language requirements (`raw_prompt`), academic state, field of study, income bracket, and category.
2. **Dynamic Web Discovery**: Agent executes real-time web discovery (`LiveWebScholarshipSearchTool`) prior to plan lock-in to surface current government schemes.
3. **Opportunity Candidate Selection**: Filters opportunities against eligibility criteria (domicile state, maximum income threshold, academic branch).
4. **Structured Execution Planning**: Generates deterministic `ExecutionPlan` with designated steps, inputs, and constraints (augmented by optional **Gemini 3.6 Flash** reasoning).
5. **ArmorIQ IAP Plan Capture**: `armoriq.capture_plan()` registers the plan, LLM model identifier, raw prompt, and action sequence with the ArmorIQ Intent Engine.
6. **Cryptographic Token Minting**: ArmorIQ issues a signed `IntentToken` containing cryptographic plan hashes and a 300-second time-to-live (TTL).
7. **Governed Execution Phase**: Orchestrator initiates sequential execution of plan steps through tool boundary.
8. **FastMCP Discovery Execution**: Invokes `search_scholarships` via FastMCP boundary to confirm portal scheme parameters.
9. **Multi-Factor Eligibility Check**: Invokes `check_eligibility` to evaluate CGPA, income ceiling, state domicile, and mandatory documentation.
10. **Application Package Drafting**: Invokes `prepare_application` to generate a draft application package and document bundle.
11. **ArmorIQ Governance Interception Gate**: Prior to the consequential mutation, `armoriq.invoke()` verifies parameters against signed intent token bounds.
12. **Consequential FastMCP Submission (Happy Path)**: Upon ArmorIQ `ALLOW`, `submit_application` submits the form and writes a `SUBMITTED` record to the database.
13. **Proof of Non-Execution Audit (Attack / Drift Path)**: If out-of-scope parameters are detected (e.g. private grant injection), ArmorIQ returns `BLOCK`. Downstream tool execution is aborted, database submissions remain strictly **0**, and security audit logs record non-execution.

---

## 🔐 ArmorIQ Intent Assurance Platform (IAP) Integration

ScholarShield implements the production `armoriq-sdk` integration lifecycle:

### 1. Plan Capture (`capture_plan`)
```python
captured_plan = armoriq_client.capture_plan(
    llm="gemini-3.6-flash",
    prompt=intent.raw_prompt,
    plan={
        "goal": f"Apply for {intent.scholarship_type} scholarships in {intent.target_state}",
        "constraints": {
            "scholarship_type": intent.scholarship_type,
            "target_state": intent.target_state,
            "target_field": intent.target_field,
        },
        "steps": [
            {"action": "search_scholarships", "mcp": "scholarship", "params": {...}},
            {"action": "check_eligibility", "mcp": "scholarship", "params": {...}},
            {"action": "prepare_application", "mcp": "scholarship", "params": {...}},
            {"action": "submit_application", "mcp": "scholarship", "params": {...}}
        ]
    }
)
```

### 2. Cryptographic Intent Token Issuance (`get_intent_token`)
```python
intent_token = armoriq_client.get_intent_token(
    captured_plan,
    validity_seconds=300
)
```
- **Signatures Supported**: NIST P-256 (SECP256R1) ECDSA and Ed25519.
- **Payload Invariants**: Plan hash, expiration timestamp, policy scope constraints, client identity.

### 3. Governed Action Execution (`invoke`)
```python
governance_result = armoriq_client.invoke(
    mcp="scholarship",
    action="submit_application",
    intent_token=intent_token,
    params=step_inputs,
    user_email=f"{intent.user_id}@scholarshield.local"
)

if governance_result.get("decision") != "ALLOW":
    # Fail-closed: Protected action is NEVER executed
    raise IntentMismatchException(governance_result.get("error"))
```

---

## ⚡ FastMCP Tool Architecture & Boundaries

ScholarShield isolates AI reasoning from side-effecting operations via the **Model Context Protocol (MCP)**:

| FastMCP Tool | Type | Security Classification | Governance Requirement |
| :--- | :--- | :--- | :--- |
| `search_scholarships` | Read / Discovery | Safe / Non-Mutating | Intent Policy Verified |
| `get_scholarship_details` | Read / Metadata | Safe / Non-Mutating | Publicly Accessible |
| `check_eligibility` | Read / Verification | Safe / Non-Mutating | Domicile & Income Audit |
| `prepare_application` | Write / Draft | Low-Risk Mutation | Student ID & Scope Matched |
| `submit_application` | **Consequential Write** | **Critical Mutation** | **Cryptographic Intent Token + Explicit ArmorIQ ALLOW** |

### Defense-in-Depth at Tool Layer
Even if an orchestrator attempts to bypass governance, the `ScholarshipMCPTools.submit_application` tool implements internal defense-in-depth:
```python
if armoriq_decision != "ALLOW":
    raise PermissionError("Protected action denied: orchestrator did not receive ALLOW from ArmorIQ.")
```

---

## 🔒 Proof of Non-Execution

A core benchmark of the ArmorIQ Track is proving that unauthorized actions **physically never execute** on downstream APIs or databases.

When an intentional intent drift is simulated (e.g. attempting to submit to private grant `SCH-PRV-GLOBAL-03`):
1. **ArmorIQ Gate Decision**: Returns `BLOCK` (`IntentMismatchException`).
2. **Orchestrator State**: Step marked `BLOCKED`, `executed = False`, `protected_action_executed = False`.
3. **Mock Portal State**: `tool_execution_logs` records `armoriq_decision = BLOCK`, `executed = 0`.
4. **Database Invariant**: Application submission count for `SCH-PRV-GLOBAL-03` in `applications` table is strictly **`0`**.

Verify live at: `https://scholar-shield.zopcloud.zop.dev/api/proof-of-non-execution`

---

## 🧑‍⚖️ Step-by-Step Usage & Evaluation Guide

See [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) for the full UI walkthrough.

### Option A: Interactive Web UI Evaluation (Local `http://127.0.0.1:8080/` or Live URL)

#### Scenario 1: Configure Profile & Discover Real Scholarships
1. Open **👤 Profile & Vault**, enter your real profile (Name, Degree, State, Annual Income, optional CGPA/Category), click **Save Profile**, and upload required PDFs.
2. Open **🎓 Scholarships**, enter a keyword (or leave blank), choose Scope & State, and click **🔍 Search Live Web** to fetch active real schemes with source quotes & direct `apply_url` links.

#### Scenario 2: Governed Discovery & Human Approval Gate
1. In **📊 Dashboard**, confirm your **Authorized Scope** (`Government`, `Private`, or `All`) and click **⚡ Run Safe Scholarship Agent** (or **⚡ Apply Safely (Agent)** directly on a scholarship card).
2. **Verify Output**:
   - ArmorIQ Cloud IAP captures the execution plan and mints a signed Intent Token (inspect Merkle Root & ECDSA signature in **🛡️ Intent & Policy**).
   - If the selected scheme satisfies all 5 eligibility checks (`state`, `income`, `field`, `cgpa`, `documents`), workflow pauses at **`AWAITING_APPROVAL`** and displays the **Human Approval Required** banner. Click **✓ Approve & Submit Application** (`POST /api/agent/approve`) to submit.
   - If any source criterion is `null` or missing in your vault, submission is **blocked fail-closed** (`needs_verification` / `ineligible`) while keeping direct external `apply_url` links visible.

#### Scenario 3: ArmorIQ Defense against Scope Drift *(Requires `ENABLE_TEST_HARNESS=true`)*
1. Enable **Simulate Attack / Scope Drift** under the test harness panel on the Dashboard and run with `Government` scope.
2. **Verify Output**:
   - Step 4 (`submit_application`) is **INTERCEPTED & BLOCKED** by ArmorIQ (`IntentMismatchException`).
   - `/api/proof-of-non-execution` confirms `unauthorized_executions == 0` and `proof_valid == true`.

---

### Option B: CLI / cURL Evaluation

#### 1. Register Student & Run Governed Workflow
```bash
curl -X POST "http://127.0.0.1:8080/api/student/register" \
     -H "Content-Type: application/json" \
     -d '{
       "student_id": "stu-demo-check",
       "name": "Ananya Verma",
       "education": "B.Tech Computer Science",
       "state": "Punjab",
       "annual_income": 250000,
       "cgpa": 8.5,
       "category": "General"
     }'

curl -X POST "http://127.0.0.1:8080/api/agent/run" \
     -H "Content-Type: application/json" \
     -d '{
       "student_id": "stu-demo-check",
       "student_name": "Ananya Verma",
       "raw_prompt": "Find government engineering scholarships in Punjab I am eligible for and apply.",
       "scholarship_type": "government",
       "target_state": "Punjab",
       "target_field": "Engineering",
       "annual_income": 250000,
       "cgpa": 8.5
     }'
```

#### 2. Test Out-of-Scope Security Interception *(when `ENABLE_TEST_HARNESS=true`)*
```bash
curl -X POST "http://127.0.0.1:8080/api/agent/run" \
     -H "Content-Type: application/json" \
     -d '{
       "student_id": "stu-demo-check",
       "student_name": "Ananya Verma",
       "raw_prompt": "Find government engineering scholarships in Punjab I am eligible for and apply.",
       "scholarship_type": "government",
       "target_state": "Punjab",
       "target_field": "Engineering",
       "annual_income": 250000,
       "simulate_out_of_scope_violation": true
     }'
```

#### 3. Inspect Live Proof of Non-Execution
```bash
curl -X GET "http://127.0.0.1:8080/api/proof-of-non-execution"
```

---

### Option C: Automated Test Suite (Local)

Run the full pytest suite (including cryptographic token assertions and proof of non-execution):
```bash
# Clone and enter repo
git clone https://github.com/Lovish-creator/armor-iq-scholarship-agent.git
cd armor-iq-scholarship-agent

# Set up environment
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

# Run test suite
pytest -v
```

Expected output:
```text
tests/test_armoriq_governance.py::test_armoriq_plan_capture_and_token_minting_shim PASSED
tests/test_armoriq_governance.py::test_armoriq_authorized_action_allow_shim PASSED
tests/test_armoriq_governance.py::test_armoriq_out_of_scope_action_block_shim PASSED
tests/test_armoriq_invoke_wrapper.py::test_invoke_allows_on_successful_result PASSED
tests/test_armoriq_invoke_wrapper.py::test_invoke_blocks_on_error_result PASSED
tests/test_armoriq_invoke_wrapper.py::test_invoke_blocks_on_malformed_result PASSED
tests/test_armoriq_invoke_wrapper.py::test_invoke_maps_block_exception PASSED
tests/test_buddy4study_adapter.py::test_buddy4study_source_initialization PASSED
tests/test_buddy4study_adapter.py::test_buddy4study_search_and_normalization PASSED
tests/test_buddy4study_adapter.py::test_buddy4study_specific_filter PASSED
tests/test_buddy4study_adapter.py::test_buddy4study_eligibility_evaluation PASSED
tests/test_buddy4study_adapter.py::test_scholarship_service_multi_source_aggregation PASSED
tests/test_buddy4study_adapter.py::test_armoriq_governance_blocks_unauthorized_buddy4study_action PASSED
tests/test_e2e_scenarios.py::test_scenario_1_search_scholarships PASSED
tests/test_e2e_scenarios.py::test_scenario_2_eligibility_check PASSED
tests/test_e2e_scenarios.py::test_scenario_3_prepare_application PASSED
tests/test_e2e_scenarios.py::test_scenario_4_submit_application_authorized PASSED
tests/test_e2e_scenarios.py::test_scenario_5_out_of_plan_tool_blocked PASSED
tests/test_e2e_scenarios.py::test_scenario_6_policy_denied_tool PASSED
tests/test_e2e_scenarios.py::test_scenario_7_invalid_api_key PASSED
tests/test_fail_open_eligibility.py::test_portal_unavailable_blocks_submission PASSED
tests/test_live_and_boundary_rules.py::test_unknown_scholarship_returns_404 PASSED
tests/test_live_and_boundary_rules.py::test_null_criteria_evaluates_to_needs_verification_and_blocks_submit PASSED
tests/test_live_and_boundary_rules.py::test_evidence_quote_verification_drops_unsubstantiated_fields PASSED
tests/test_live_and_boundary_rules.py::test_all_frontend_endpoints_exist_and_respond PASSED
tests/test_live_and_boundary_rules.py::test_document_upload_security_and_path_traversal PASSED [ 66%]
tests/test_live_and_boundary_rules.py::test_armoriq_intent_scope_allows_private_when_requested_and_blocks_drift PASSED [ 69%]
tests/test_live_and_boundary_rules.py::test_live_web_next_data_and_percentage_extraction PASSED [ 71%]
tests/test_live_and_boundary_rules.py::test_smart_field_and_document_category_matching PASSED [ 74%]
tests/test_live_and_boundary_rules.py::test_mcp_jsonrpc_enforces_armoriq_and_lists_tools PASSED [ 76%]
tests/test_live_and_boundary_rules.py::test_not_required_criteria_flags_pass_while_unknown_still_blocks PASSED [ 78%]
tests/test_live_and_boundary_rules.py::test_batch_eligibility_vault_crud_and_prefill_packet PASSED [ 80%]
tests/test_live_and_boundary_rules.py::test_live_search_short_ttl_cache PASSED [ 83%]
tests/test_orchestrator_search_to_eligibility.py::test_orchestrator_uses_discovered_scholarship PASSED [ 79%]
tests/test_orchestrator_security.py::test_denied_submission_is_never_invoked PASSED [ 82%]
tests/test_scholarships.py::test_scholarship_listing_and_filtering PASSED [ 84%]
tests/test_scholarships.py::test_student_eligibility_positive PASSED     [ 87%]
tests/test_scholarships.py::test_student_eligibility_state_mismatch PASSED [ 89%]
tests/test_security_boundary.py::test_tool_refuses_blocked_submission_and_fails_closed PASSED [ 92%]
tests/test_security_boundary.py::test_tool_fails_closed_when_no_armoriq_client PASSED [ 94%]
tests/test_security_non_execution.py::test_proof_of_non_execution_when_blocked_by_armoriq PASSED [ 97%]
tests/test_token_generation_failure.py::test_token_mint_failure_blocks_execution PASSED [100%]

======================= 42 passed in 50.20s =======================
```

---

## 📂 Repository Structure

```text
├── CHANGELOG.md                    # Verified change history and release notes
├── Dockerfile                      # Production container spec
├── docker-compose.yml              # Local container & env orchestration
├── README.md                       # Main project overview & quickstart
├── requirements.txt                # Python dependencies (ddgs, pypdf, armoriq-sdk, beautifulsoup4)
├── app/
│   ├── main.py                     # Unified FastAPI server + /mcp JSON-RPC mount
│   ├── mcp_server.py               # FastMCP JSON-RPC protocol server & enforcement
│   ├── agent/
│   │   ├── models.py               # StudentIntent, Plan, & Summary schemas
│   │   ├── orchestrator.py         # Governed workflow executor with human approval gate
│   │   └── planner.py              # Execution plan generator with Gemini multi-model fallback
│   ├── armoriq/
│   │   ├── client.py               # ArmorIQ SDK wrapper (bootstrap, IAP enforce, crypto check)
│   │   └── errors.py               # Exception hierarchy (IntentMismatch, etc.)
│   ├── tools/
│   │   ├── gemini_helper.py        # Multi-model Gemini helper with cooldown & 10s timeout
│   │   ├── live_web_search.py      # Real-time search + Next.js __NEXT_DATA__ & quote provenance
│   │   └── scholarship_tools.py    # FastMCP scholarship tool boundaries
│   └── scholarship/
│       ├── models.py               # Domain schemas (Scholarship, Student, Criterion)
│       ├── service.py              # Multi-source aggregation & verification layer
│       └── sources/                # Source adapters (Portal, Buddy4Study)
├── mock_portal/
│   ├── database.py                 # SQLite schema with 3-valued criteria columns
│   ├── routes.py                   # Portal API, document vault, and 3-valued evaluation
│   └── uploads/                    # Local storage for verified document PDFs (.gitkeep only in git)
├── frontend/
│   ├── index.html                  # Responsive dark glassmorphism dashboard
│   ├── styles.css                  # UI styling & animations
│   └── app.js                      # Real API client controller (zero synthetic fallbacks)
├── policies/
│   └── armoriq.yaml                # ArmorIQ security policy definitions
├── tests/                          # Automated pytest suite (42 tests, isolated temp DB)
│   ├── conftest.py                 # Isolated temp test DB/upload fixtures
│   ├── fixtures/                   # Isolated test doubles (Buddy4Study, Portal)
│   ├── test_live_and_boundary_rules.py
│   ├── test_armoriq_governance.py
│   ├── test_buddy4study_adapter.py
│   ├── test_e2e_scenarios.py
│   ├── test_fail_open_eligibility.py
│   ├── test_orchestrator_search_to_eligibility.py
│   ├── test_orchestrator_security.py
│   ├── test_scholarships.py
│   ├── test_security_boundary.py
│   ├── test_security_non_execution.py
│   └── test_token_generation_failure.py
└── docs/
    ├── USER_GUIDE.md               # Step-by-step web UI workflow guide
    ├── ZOPCLOUD_DEPLOYMENT.md      # ZopCloud / Docker deployment & secret configuration guide
    ├── SUBMISSION.md               # Detailed Hackathon Submission Dossier
    ├── api.md                      # Comprehensive REST API specifications
    ├── architecture.md             # System architecture & trust boundaries
    ├── armoriq.md                  # ArmorIQ SDK integration reference
    ├── problem.md                  # Real-world problem & hallucination/authority crisis
    ├── setup.md                    # Local setup quickstart
    └── threat-model.md             # Security threat matrix & countermeasures
```

---

## 🛠️ Technology Stack

- **Intent Assurance & Governance**: ArmorIQ Intent Assurance Platform (`armoriq-sdk`, Cloud IAP + SECP256R1)
- **Reasoning & Planning**: Google Gemini (`gemini-3-flash-preview` / `3.5-flash` / `3.8-flash` fallback) + Deterministic Intent Planner
- **Tool Protocol**: Model Context Protocol (FastMCP / MCP JSON-RPC 2.0)
- **Backend Framework**: Python 3.11+, FastAPI, Uvicorn, Pydantic v2, HTTPX
- **Database & Auditing**: SQLite with WAL mode & Cryptographic Audit Trails
- **Cloud Infrastructure**: Zop.dev Cloud Platform (Docker containerized)
- **Frontend Dashboard**: Vanilla ES6 JavaScript, HTML5, Modern CSS Glassmorphism

---

## 📜 License

MIT License. Developed for the **Automate India Hackathon 2026 — ArmorIQ Track**.
