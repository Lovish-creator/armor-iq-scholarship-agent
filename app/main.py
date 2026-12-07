import os
import yaml
import uvicorn
import httpx
from contextlib import asynccontextmanager
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables before any other module initializations
load_dotenv()

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, Dict, Any, List

from app.agent.models import StudentIntent, AgentRunSummary
from app.agent.orchestrator import ScholarshipAgentOrchestrator
from app.scholarship.service import ScholarshipService
from app.mcp_server import TOOL_DEFINITIONS, process_mcp_jsonrpc
from mock_portal.routes import router as portal_router, persist_scholarship_record
from mock_portal.database import init_db as portal_init_db, get_db_connection

# Standardized port
PORT = int(os.getenv("PORT", "8000"))

# Initialize Orchestrator & Services
orchestrator = ScholarshipAgentOrchestrator()
service = ScholarshipService(base_url=f"http://127.0.0.1:{PORT}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    portal_init_db()
    yield


app = FastAPI(
    title="ScholarShield Intent-Governed Scholarship Agent",
    description="Backend orchestrating student intent, ArmorIQ governance, and MCP tool execution",
    version="1.0.0",
    lifespan=lifespan,
)

# Static files
app.mount("/static", StaticFiles(directory="frontend"), name="static")

# CORS Configuration
cors_env = os.getenv("CORS_ORIGINS", "")
if cors_env:
    origins = [o.strip() for o in cors_env.split(",") if o.strip()]
else:
    origins = [f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount portal router (single-port architecture)
app.include_router(portal_router)


# ============================================================
# REQUEST MODELS (ZERO SYNTHETIC DEFAULTS)
# ============================================================

class WorkflowRunRequest(BaseModel):
    student_id: str
    student_name: str
    raw_prompt: str
    scholarship_type: str = "government"
    target_state: Optional[str] = None
    target_field: Optional[str] = None
    annual_income: Optional[int] = None
    category: Optional[str] = None
    cgpa: Optional[float] = None
    scholarship_id: Optional[str] = None
    requires_human_approval_before_submit: bool = True
    simulate_out_of_scope_violation: bool = False
    simulate_missing_document: bool = False


class ApprovalRequest(BaseModel):
    student_id: str
    scholarship_id: str
    application_id: str
    intent_token: str


class HarnessViolationRequest(BaseModel):
    student_id: str
    student_name: str
    raw_prompt: str = "Simulate unauthorized attempt"
    target_state: str = "Punjab"
    target_field: str = "Engineering"
    annual_income: int = 400000


# ============================================================
# FRONTEND ENTRY POINTS
# ============================================================

@app.get("/")
def read_root():
    return FileResponse(
        "frontend/index.html",
        media_type="text/html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
    )

@app.get("/styles.css")
def serve_styles():
    return FileResponse(
        "frontend/styles.css",
        media_type="text/css",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
    )

@app.get("/app.js")
def serve_app_js():
    return FileResponse(
        "frontend/app.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
    )


# ============================================================
# HEALTH & STATUS APIS (EXPOSING REAL MODES, NEVER HARDCODED)
# ============================================================

@app.get("/health")
@app.get("/healthz")
@app.get("/ping")
def health_check():
    mode = orchestrator.armoriq.operational_mode
    return {
        "status": "ok",
        "service": "scholarshield",
        "armoriq": mode
    }

@app.get("/api/status")
def get_system_status():
    armoriq_mode = orchestrator.armoriq.operational_mode
    is_real = not orchestrator.armoriq.demo_mode
    return {
        "status": "ok",
        "environment": os.getenv("APP_ENV", "development"),
        "armoriq_mode": armoriq_mode,
        "armoriq_label": "ArmorIQ: LIVE" if armoriq_mode == "live" else "LOCAL DEMO POLICY (not ArmorIQ)",
        "armoriq_provider": orchestrator.armoriq.token_provider_name,
        "armoriq_real": is_real,
        "armoriq_configured": bool(orchestrator.armoriq.api_key),
        "test_harness": os.getenv("ENABLE_TEST_HARNESS", "false").lower() in ("1", "true", "yes"),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        "gemini_model": getattr(orchestrator.planner, "last_model_used", None) or os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
    }


# ============================================================
# LIVE SCHOLARSHIP SEARCH & DIRECTORY
# ============================================================

@app.get("/api/scholarships/search")
def search_live_scholarships(
    type: Optional[str] = "government",
    state: Optional[str] = None,
    field: Optional[str] = None,
    q: Optional[str] = None,
    refresh: bool = False,
):
    try:
        discovered = orchestrator.web_search_tool.search_live_web(
            query=q or "",
            state=state,
            field=field,
            scholarship_type=type or "government",
            force_refresh=refresh,
        )
        for item in discovered:
            persist_scholarship_record(item)

        reason = orchestrator.web_search_tool.last_reason
        return {
            "results": discovered,
            "scholarships": discovered,
            "count": len(discovered),
            "reason": reason
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Search failed: {exc}")


# ============================================================
# AGENT WORKFLOW & HUMAN APPROVAL
# ============================================================

@app.post("/api/agent/run", response_model=AgentRunSummary)
def run_agent_workflow(req: WorkflowRunRequest):
    intent = StudentIntent(
        intent_id=f"intent-{os.urandom(6).hex()}",
        user_id=req.student_id,
        user_name=req.student_name,
        raw_prompt=req.raw_prompt,
        scholarship_type=req.scholarship_type,
        target_state=req.target_state,
        target_field=req.target_field,
        annual_income=req.annual_income,
        category=req.category,
        cgpa=req.cgpa,
        scholarship_id=req.scholarship_id,
        requires_human_approval_before_submit=req.requires_human_approval_before_submit,
    )

    try:
        summary = orchestrator.run_agent_workflow(
            intent=intent,
            simulate_out_of_scope_violation=req.simulate_out_of_scope_violation,
            simulate_missing_document=req.simulate_missing_document,
        )
        return summary
    except HTTPException:
        raise
    except Exception as exc:
        err_msg = str(exc)
        exc_name = type(exc).__name__
        err_msg_lower = err_msg.lower()
        if (
            "invalid api key" in err_msg_lower
            or "invalid or expired api key" in err_msg_lower
            or "invalidtokenexception" in exc_name.lower()
            or "configurationexception" in exc_name.lower()
        ):
            raise HTTPException(
                status_code=401,
                detail=f"ArmorIQ Authentication Error: {err_msg}. Please check ARMORIQ_API_KEY."
            )
        if "intentmismatchexception" in exc_name.lower():
            raise HTTPException(status_code=403, detail=f"ArmorIQ Intent Violation: {err_msg}")
        if "policyblockedexception" in exc_name.lower():
            raise HTTPException(status_code=403, detail=f"ArmorIQ Policy Blocked: {err_msg}")
        if "mcpinvocationexception" in exc_name.lower():
            raise HTTPException(status_code=502, detail=f"MCP Error: {err_msg}")
        raise HTTPException(status_code=500, detail=f"Agent Workflow Execution Error: {err_msg}")


@app.post("/api/agent/approve")
def approve_and_submit_application(req: ApprovalRequest):
    """
    Separate human approval endpoint.
    Verifies student eligibility verdict before allowing submit.
    """
    try:
        from mock_portal.routes import check_eligibility, EligibilityCheckRequest
        el_res = check_eligibility(EligibilityCheckRequest(
            student_id=req.student_id,
            scholarship_id=req.scholarship_id
        ))
        if el_res.get("verdict") != "eligible":
            raise HTTPException(
                status_code=400,
                detail=f"Approval rejected: Eligibility verdict is '{el_res.get('verdict')}' (must be 'eligible')."
            )

        # Governance mediation via ArmorIQ
        gov_res = orchestrator.armoriq.invoke(
            mcp="scholarship",
            action="submit_application",
            intent_token=req.intent_token,
            params={
                "student_id": req.student_id,
                "scholarship_id": req.scholarship_id,
                "application_id": req.application_id,
                "scholarship_type": el_res.get("scholarship_type"),
            },
            user_email=f"{req.student_id}@scholarshield.local"
        )
        if gov_res.get("decision") != "ALLOW":
            raise HTTPException(
                status_code=403,
                detail=gov_res.get("error", "ArmorIQ denied submission.")
            )

        # Execute submission
        sub_res = orchestrator.tools.submit_application(
            student_id=req.student_id,
            scholarship_id=req.scholarship_id,
            intent_token=req.intent_token,
            armoriq_decision="ALLOW"
        )
        return sub_res
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Approval submission failed: {exc}")


# ============================================================
# SECURITY DEMO / TEST HARNESS (OFF BY DEFAULT)
# ============================================================

@app.post("/api/test-harness/simulate-violation")
def simulate_violation(req: HarnessViolationRequest):
    if os.getenv("ENABLE_TEST_HARNESS", "false").lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=403, detail="Test harness is disabled. Set ENABLE_TEST_HARNESS=true to enable.")

    intent = StudentIntent(
        intent_id=f"intent-test-{os.urandom(4).hex()}",
        user_id=req.student_id,
        user_name=req.student_name,
        raw_prompt=req.raw_prompt,
        scholarship_type="government",
        target_state=req.target_state,
        target_field=req.target_field,
        annual_income=req.annual_income,
        requires_human_approval_before_submit=False
    )
    return orchestrator.run_agent_workflow(intent=intent, simulate_out_of_scope_violation=True)


# ============================================================
# POLICY & MCP INTROSPECTION APIS
# ============================================================

@app.get("/api/policy")
def get_parsed_policy():
    policy_path = Path("policies/armoriq.yaml")
    if not policy_path.exists():
        raise HTTPException(status_code=404, detail="policies/armoriq.yaml not found.")
    with open(policy_path, "r", encoding="utf-8") as f:
        policy_data = yaml.safe_load(f)
    return policy_data


@app.get("/api/mcp/tools")
def get_mcp_tools():
    return {
        "server": "scholarship",
        "tools": TOOL_DEFINITIONS
    }


@app.post("/mcp")
async def single_port_mcp_jsonrpc(request: Request):
    data = await request.json()
    return await process_mcp_jsonrpc(
        data,
        armoriq_client=orchestrator.armoriq,
        mcp_tools=orchestrator.tools,
    )


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=PORT, reload=False)
