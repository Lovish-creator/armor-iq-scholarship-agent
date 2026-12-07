# Threat Model & Security Policy

## Assets Protected
1. **Student Authority**: Preventing autonomous agents from expanding granted intent into unauthorized scholarship categories, geographic scopes, or external actions.
2. **Student Identity & Document Vault**: Protecting uploaded certificates (`.pdf`), extracted OCR metadata, and academic/financial attributes.
3. **Database & Application Integrity**: Ensuring only explicitly eligible, cryptographically authorized, and human-approved submissions mutate persistent records.

## Threat Vectors & Implemented Countermeasures

| Threat Vector | Description | Countermeasure | Verification / Evidence |
| :--- | :--- | :--- | :--- |
| **Agent Reasoning / Scope Drift** | Agent autonomously attempts private grant submission (e.g., `SCH-PRV-GLOBAL-03`) while student only authorized `government` schemes. | ArmorIQ `capture_plan` binds `policy.scholarship_type` & `target_state`; `ArmorIQWrapperClient.invoke()` verifies SECP256R1 token signature, expiry, and `/iap/sdk/enforce` scope. | `IntentMismatchException` / `BLOCK` logged (`executed = 0`); `submit_application` never invoked. |
| **LLM Hallucination & Synthetic Fallbacks** | Scraper or LLM fabricates fake eligibility thresholds, deadlines, or fallback scholarship IDs. | `verify_field_evidence()` drops any criterion lacking a verbatim substring quote; missing criteria stay `null`; unknown scholarship IDs return `404`; empty searches return `NO_RESULTS`. | `needs_verification` verdict blocks submission; UI shows `Unavailable` / `Not stated`. |
| **Fail-Open Eligibility Bypass** | Portal API error or missing criteria/document causes agent to proceed anyway. | Three-valued logic (`pass` / `fail` / `unknown`); `submit_application` requires explicit `verdict == "eligible"` AND `is_eligible == True` before approval or submission. | Blocked at orchestrator & portal gates; verified in `tests/test_fail_open_eligibility.py`. |
| **Direct Tool / MCP Bypass** | Attacker calls `/mcp` (`scholarship.submit_application`) or `ScholarshipMCPTools` with a forged token or skipped ArmorIQ check. | Unified `/mcp` calls `orchestrator.armoriq.invoke()`; `ScholarshipMCPTools.submit_application` enforces `armoriq_decision == "ALLOW"` and real client presence. | Forge attempt returns MCP `isError: True`; `unauthorized_executions == 0`. |
| **Malicious File Upload / Path Traversal** | Uploading `.exe`/HTML renamed to `.pdf` or filename `../../../../evil.pdf`. | Extension check, `%PDF-` magic-byte header validation, 10 MB size cap, and UUID filename randomization on disk (`safe_name`). | HTTP 400 on invalid files; traversal path stripped cleanly. |
| **Silent OCR Profile Overwrite** | Untrusted PDF text injects altered income/CGPA/state directly into student profile. | OCR extracts only nullable `suggested_profile_updates` returned for explicit human confirmation via "Confirm & Apply to Profile". | Student DB record unchanged until user confirms. |
| **Duplicate Replay Submission** | Re-submitting the same `(student_id, scholarship_id)` inflates tool execution counters vs applications table. | Idempotent check on existing `SUBMITTED` row returns receipt without adding duplicate `executed=1` submission logs. | `/api/proof-of-non-execution` invariant `total_submissions == executed_submissions` stays `True`. |
| **Test Pollution & Secret Leakage** | Test suites seeding dummy rows into production SQLite or `.env` secrets committed to git. | `tests/conftest.py` isolates every pytest session via `tempfile.mkdtemp`; `.gitignore` ignores `.env`, `*.db`, and uploaded files. | Production DB stays clean (`0` dummy rows); `.env` untracked. |
