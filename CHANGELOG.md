# Changelog

## 2026-12-07 — Workflow, Cache, Vault CRUD & Pre-Fill Handoff Upgrade
- **Explicit `not_required` vs `unknown` eligibility criteria (`app/tools/live_web_search.py`, `mock_portal/database.py`, `mock_portal/routes.py`)**: Extracted verbatim `"no income limit"` and `"no minimum marks/CGPA"` source quotes into `criteria_flags` (`not_required`), allowing verified open schemes to evaluate `pass` while unstated fields continue to fail closed (`unknown` -> `needs_verification`).
- **Short-TTL SQLite Live Search Cache (`search_cache`)**: Added 15-minute `LIVE_SEARCH_CACHE_TTL_SECONDS` caching with `refresh=true` bypass on `/api/scholarships/search`.
- **Batch Eligibility Comparison (`POST /api/eligibility/batch-check`)**: Evaluates and ranks all discovered/directory scholarships (`eligible` -> `needs_verification` -> `ineligible`) directly from both Dashboard and Scholarships UI tabs.
- **Document Vault Management (`student_documents`)**: Added `GET /api/documents/{student_id}` and `DELETE /api/documents/{student_id}/{doc_id}` with safe disk cleanup and UI remove controls.
- **Verified External Portal Pre-Fill Packet (`GET /api/applications/{application_id}/prefill-packet`)**: Generates copyable/downloadable JSON handoff packets paired with `apply_url` for finishing OTP/CAPTCHA steps on official portals.

## 2026-12-07 — Real-World Readiness, ArmorIQ Live IAP & Discrepancy Cleanup (`b29d203`)

### Security, Governance & Zero Synthetic Data
- **Removed repo test pollution & seeded demo leaks**: Deleted `mock_portal/uploads/LO_SIGNATURE.JPG`, leftover test PDFs, and pre-polluted SQLite DB; added `mock_portal/uploads/.gitkeep` and isolated `pytest` via `tempfile.mkdtemp` in `tests/conftest.py` (`SCHOLARSHIP_DB_PATH`, `SCHOLARSHIP_UPLOAD_DIR`).
- **Fixed ArmorIQ Cloud IAP live enforcement (`app/armoriq/client.py`)**:
  - Added automatic `client.bootstrap()` resolution so misconfigured org-ID strings resolve to the true registered `agentId`.
  - Tracked minted SDK tokens and captured execution plans per token ID cleanly across workflow and approval calls.
  - Enforced user-selected `scholarship_type` scope (`government`, `private`, or `all`) while blocking `private` scope drift under `government` plans, checking token expiration, SECP256R1 signatures, `denied_tools`, and calling Cloud `/iap/sdk/enforce` + `/iap/audit`.
  - Exposed both `mode`/`operational_mode` and `token_provider`/`provider` cleanly in token telemetry.
- **Secured `/mcp` & fail-closed submission gates (`app/mcp_server.py`, `app/main.py`, `mock_portal/routes.py`)**:
  - Unified `/mcp` on the single-port FastAPI server sharing `orchestrator.armoriq`.
  - Enforced server-side `armoriq.invoke()` inside `submit_application` JSON-RPC handler.
  - Made `submit_application` idempotent so repeat submissions do not unbalance `proof_valid`, and enforced `unauthorized_executions == 0`.

### Real Scholarship Discovery, Eligibility & Performance
- **Live discovery overhaul (`app/tools/live_web_search.py`, `app/scholarship/sources/buddy4study.py`)**:
  - Replaced deprecated `duckduckgo_search` with `ddgs` (`requirements.txt`), removed `site:` operator queries that failed in DDGS, filtered HTTP non-200 / Cloudflare challenge pages, parsed Buddy4Study Next.js `__NEXT_DATA__` SSR data, fixed greedy date regex truncation (`31-12-2026`), added verbatim `% marks -> min_cgpa` extraction, and added wall-clock latency bounds.
- **Multi-model Gemini fallback (`app/tools/gemini_helper.py`, `app/agent/planner.py`)**:
  - Added bounded HTTP timeouts (`10s`), single retry per attempt, model cooldown caching on 429/404, and fallback ordering across `gemini-3-flash-preview`, `gemini-3.5-flash`, and `gemini-3.8-flash`.
- **Smarter candidate ranking & three-valued eligibility (`app/agent/orchestrator.py`, `mock_portal/routes.py`)**:
  - Ranked live discovered schemes by open deadlines, academic field fit, criteria completeness, and direct `apply_url`.
  - Added whole-token academic discipline clusters, `All India`/`Pan India` + case-insensitive state matching, canonical Indian document category matching, and profile registration aliases while failing closed (`needs_verification` / `ineligible`) when criteria or documents are missing.

### Frontend UI, Scripts & Documentation Parity
- Fixed live search response key parsing (`data.scholarships || data.results`), audit log array rendering, fake draft token removal, card `Apply Safely (Agent)` workflow button, inline scope selector, keyword search box, CGPA/category/email inputs, uploaded vault list, applications receipt list, and missing card/badge CSS rules across `frontend/index.html`, `frontend/app.js`, and `frontend/styles.css`.
- Fixed `scripts/import_checks.py`, `scripts/post_run.py`, `scripts/test_api_keys.py`, `scripts/test_buttons.py`, `scripts/deep_button_audit.py`, `run_agent.py`, `docker-compose.yml`, `.env.example`, and documentation under `docs/` and `README.md`.
- Verified **39/39 pytest tests passing** (`tests/test_live_and_boundary_rules.py` expanded with 4 new regression tests) and live HTTP end-to-end execution against ArmorIQ Cloud IAP and live Buddy4Study/DDGS discovery.
