# ZopCloud & Docker Deployment Guide

Guide for building, configuring, and verifying **ScholarShield** (`Dockerfile` + `docker-compose.yml`) on Zop.dev Cloud or any container runtime.

---

## 1. Architecture Fit for Single-Port Cloud Containers
- Single unified FastAPI server (`app.main:app`) serves UI static assets (`/`), Portal APIs (`/api/student/*`, `/api/scholarships*`, `/api/eligibility/*`, `/api/applications*`, `/api/proof-of-non-execution`), Agent Governance APIs (`/api/agent/*`, `/api/status`, `/api/policy`), Healthchecks (`/health`, `/healthz`, `/ping`), and FastMCP JSON-RPC (`/mcp`) on one port (`${PORT:-8000}`).
- [Dockerfile](file:///C:/Users/Ni/.gemini/antigravity/scratch/armor-iq-scholarship-agent/Dockerfile) binds `--host 0.0.0.0 --port ${PORT:-8000}` cleanly using Python 3.11 and `requirements.txt` (`ddgs`, `pypdf`, `beautifulsoup4`, `armoriq-sdk`, `google-genai`).

---

## 2. Required Environment Variables
Set these in ZopCloud Service Environment Secrets (**never commit `.env` to Git**):

| Variable | Recommended Value | Notes |
| :--- | :--- | :--- |
| `ARMORIQ_API_KEY` | `ak_live_...` | Live ArmorIQ API key (`ARMORIQWrapperClient` auto-resolves true registered `agentId` via `bootstrap()`). |
| `ARMORIQ_MODE` | `real` | Enforces live ArmorIQ Cloud IAP; never set `demo` in production. |
| `GEMINI_API_KEY` | Your Google GenAI key | Powers planner reasoning & document/page extraction with automatic multi-model fallback. |
| `GEMINI_MODEL` | `gemini-3-flash-preview` | Primary verified model; falls back across `gemini-3.5-flash` and `gemini-3.8-flash`. |
| `SINGLE_PORT` | `true` | Routes internal service calls within the unified FastAPI process. |
| `PORT` | `8000` (or platform injected) | Container listening port. |
| `PORTAL_BASE_URL` | `https://<your-zopcloud-domain>` | Public base URL (or `http://127.0.0.1:${PORT}` for internal loopback). |
| `CORS_ORIGINS` | `https://<your-zopcloud-domain>` | Restrict browser CORS origins in production. |
| `ENABLE_TEST_HARNESS` | `false` | **Must remain `false`** in production to keep attack/missing-doc simulation buttons disabled. |
| `LOG_LEVEL` | `INFO` | Standard structured logging level. |

---

## 3. Persistent Storage (SQLite & Uploaded PDFs)
By default, SQLite stores data at `mock_portal/scholarship_portal.db` and uploads go to `mock_portal/uploads/`. In container platforms like ZopCloud, mount a persistent disk volume (for example `/data`) and point these two environment variables to it:

```env
SCHOLARSHIP_DB_PATH=/data/scholarship_portal.db
SCHOLARSHIP_UPLOAD_DIR=/data/uploads
```

> [!IMPORTANT]
> Without a persistent volume mount, container restarts reset SQLite `students`, `scholarships`, `applications`, `tool_execution_logs`, and uploaded PDFs.

---

## 4. Deploying on ZopCloud

### Option A: Auto-Deploy / Redeploy via GitHub Integration
1. Push latest code on `main` (commit `b29d203` or newer includes `Dockerfile`, `docker-compose.yml`, and updated `requirements.txt`):
   ```bash
   git push origin main
   ```
2. Ensure `.env` is **not** committed (`.gitignore` excludes `.env`, `.env.*`, `*.db`, and uploaded files).
3. In the Zop.dev dashboard, configure the environment variables from Section 2 and trigger **Deploy / Rebuild**.

### Option B: Local Docker Compose Test Before Cloud Push
```bash
docker compose up --build
```
Check `.env` locally (read by Docker Compose variable substitution for `${ARMORIQ_API_KEY}` and `${GEMINI_API_KEY}`) before launching.

---

## 5. Post-Deploy Verification Checklist
Replace `<BASE_URL>` with `https://scholar-shield.zopcloud.zop.dev` (or your deployed domain):

1. **Health & Live ArmorIQ Status**:
   ```bash
   curl -s <BASE_URL>/health
   curl -s <BASE_URL>/api/status
   ```
   Confirm `"armoriq": "live"`, `"armoriq_real": true`, `"armoriq_provider": "Official ArmorIQ Cloud IAP"`, and `"test_harness": false`.
2. **Zero Synthetic Pre-Seeds**:
   ```bash
   curl -s <BASE_URL>/api/scholarships
   ```
   A fresh deployment returns `[]` until live discovery is run.
3. **Proof of Non-Execution Integrity**:
   ```bash
   curl -s <BASE_URL>/api/proof-of-non-execution
   ```
   Confirm `"proof_valid": true` and `"unauthorized_executions": 0`.
4. **MCP Server Capabilities**:
   ```bash
   curl -s -X POST <BASE_URL>/mcp \
     -H "Content-Type: application/json" \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
   ```
   Confirm all 4 `scholarship` tools are returned.
