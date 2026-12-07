# System Architecture

## Overview Architecture

```mermaid
flowchart TD
    A["Student Intent & Profile\n(UI / REST API)"] --> B["Orchestrator\n(app/agent/orchestrator.py)"]
    B --> S["Multi-Source Discovery\n(Portal DB + Buddy4Study + DuckDuckGo)"]
    S -->|"Verified URLs + Verbatim Quotes"| R["Deterministic Candidate Ranker\n(Deadline, Fields, Income, Apply URL)"]
    R --> P["AgentPlanner + Gemini Helper\n(gemini-3-flash-preview / fallback)"]

    P -->|"capture_plan & get_intent_token"| I["ArmorIQ Cloud IAP SDK\n(app/armoriq/client.py)"]
    I -->|"SECP256R1 Signed Token + Merkle Root"| B

    B -->|"invoke(mcp, action, token, params)"| G{"ArmorIQ Enforcement Gate\n(/iap/sdk/enforce + Local Crypto Check)"}

    G -->|"ALLOW: Scope & Crypto Valid"| E{"Three-Valued Eligibility\n& Human Approval Gate"}
    G -->|"BLOCK: Scope Drift / Denied Tool"| BLK["Security Governance Event\n(executed: 0)"]

    E -->|"verdict != 'eligible' (Fail-Closed)"| BLK
    E -->|"eligible + Human /api/agent/approve"| M["FastMCP Tool Boundary\n(/mcp JSON-RPC 2.0 + ScholarshipMCPTools)"]

    M -->|"Write Receipt"| API["Portal Application API\n(mock_portal/routes.py)"]
    API --> DB[("SQLite Portal DB\n(Zero Seeded Synthetic Rows)")]

    BLK -->|"Zero DB Mutation"| PNE["Proof of Non-Execution\n(/api/proof-of-non-execution)"]
```

## Component Boundaries & Trust Model

1. **Zero-Synthetic Data & Discovery Boundary (`app/tools/live_web_search.py`, `app/scholarship/sources/`)**:
   - Production initializes an empty SQLite database with zero demo scholarships or students.
   - Live web discovery uses DuckDuckGo (`ddgs`) and Buddy4Study Next.js `__NEXT_DATA__` SSR JSON (`brandPage.scholarships`), filtering out non-200 HTTP responses and bot challenge pages.
   - Every extracted criterion (`income_limit`, `min_cgpa`, `amount`, `deadline`, `eligible_states`, `eligible_fields`) must include a verbatim substring quote verified against the fetched page text or else remain `null`.

2. **Planning & Cryptographic Token Boundary (`app/agent/planner.py`, `app/armoriq/client.py`)**:
   - `AgentPlanner` generates deterministic 4-step workflows (`search_scholarships`, `check_eligibility`, `prepare_application`, `submit_application`) enriched with Gemini reasoning (`app/tools/gemini_helper.py` with multi-model fallback and strict request timeouts).
   - `ArmorIQWrapperClient` resolves the true registered `agentId` via `client.bootstrap()` (`ArmorIQ Cloud IAP`), captures the canonical execution plan, and mints short-lived intent tokens (`300s` TTL) with SHA-256 Merkle roots and SECP256R1 ECDSA signatures.

3. **Three-Valued Eligibility & Human Approval Boundary (`mock_portal/routes.py`, `app/agent/orchestrator.py`)**:
   - Eligibility evaluates across five criteria (`state`, `income`, `field`, `cgpa`, `documents`) with three states: `pass`, `fail`, or `unknown`.
   - Any `fail` yields `verdict = "ineligible"`; any `unknown` (`null` criterion or unspecified student field) yields `verdict = "needs_verification"`. Only `verdict = "eligible"` permits draft approval.
   - When `requires_human_approval_before_submit=True`, the workflow pauses at `AWAITING_APPROVAL` until explicit student confirmation via `POST /api/agent/approve`.

4. **Governance Proxy, MCP Tool & Persistence Boundary (`app/main.py`, `app/mcp_server.py`, `app/tools/scholarship_tools.py`)**:
   - Unified single-port FastAPI server serves the web UI, portal APIs, agent APIs, and JSON-RPC 2.0 `/mcp` endpoint sharing one `ArmorIQWrapperClient` runtime.
   - Consequential `submit_application` enforces both ArmorIQ Cloud `/iap/sdk/enforce` + cryptographic verification AND prior verified `eligible` status before recording `SUBMITTED` in SQLite idempotently.
