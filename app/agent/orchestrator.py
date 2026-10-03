import os
import logging
from typing import List, Optional, Dict, Any

import httpx

from app.agent.models import (
    StudentIntent,
    WorkflowStepResult,
    AgentRunSummary,
)
from app.agent.planner import AgentPlanner
from app.armoriq.client import ArmorIQWrapperClient
from app.armoriq.errors import (
    IntentMismatchException,
    ArmorIQException,
)
from app.tools.scholarship_tools import ScholarshipMCPTools
from app.tools.live_web_search import LiveWebScholarshipSearchTool
from mock_portal.routes import persist_scholarship_record

logger = logging.getLogger("orchestrator")


class ScholarshipAgentOrchestrator:

    def __init__(
        self,
        armoriq_client: Optional[ArmorIQWrapperClient] = None,
        tools: Optional[ScholarshipMCPTools] = None,
    ):
        self.armoriq = (
            armoriq_client
            or ArmorIQWrapperClient()
        )
        self.tools = (
            tools
            or ScholarshipMCPTools(
                armoriq_client=self.armoriq
            )
        )
        self.planner = AgentPlanner()
        self.web_search_tool = LiveWebScholarshipSearchTool()

    def run_agent_workflow(
        self,
        intent: StudentIntent,
        simulate_out_of_scope_violation: bool = False,
        simulate_missing_document: bool = False,
    ) -> AgentRunSummary:
        # Check test harness permission if simulation was requested
        test_harness_enabled = os.getenv("ENABLE_TEST_HARNESS", "false").lower() in ("1", "true", "yes")
        if (simulate_out_of_scope_violation or simulate_missing_document) and not test_harness_enabled:
            simulate_out_of_scope_violation = False
            simulate_missing_document = False

        # =====================================================
        # 1. SCHOLARSHIP CANDIDATE SELECTION
        # =====================================================
        selected_scholarship = None
        selected_scholarship_id = intent.scholarship_id

        # If user targeted a specific scholarship ID, look it up
        if selected_scholarship_id:
            try:
                detail = self.tools.get_scholarship_details(selected_scholarship_id)
                selected_scholarship = detail.get("scholarship")
            except Exception:
                selected_scholarship = None

        # Otherwise, discover scholarships matching intent criteria
        if not selected_scholarship:
            discovered = []
            try:
                service_results = self.tools.service.search_scholarships(
                    scholarship_type=intent.scholarship_type,
                    state=intent.target_state
                )
                for itm in service_results:
                    discovered.append(itm.model_dump() if hasattr(itm, "model_dump") else itm.dict())
            except Exception:
                pass

            if not discovered:
                try:
                    discovered = self.web_search_tool.search_live_web(
                        query=intent.raw_prompt,
                        state=intent.target_state,
                        field=intent.target_field,
                        scholarship_type=intent.scholarship_type,
                    )
                except Exception as exc:
                    logger.warning(f"Live scholarship search failed: {exc}")
                    discovered = []

            # Filter discovered strictly by requested type and state (NO SCOPE DRIFT FALLBACK)
            matching_candidates = []
            for item in discovered:
                if not isinstance(item, dict):
                    continue
                # Persist discovered scholarship in portal DB with real provenance
                try:
                    persist_scholarship_record(item)
                except Exception as p_err:
                    logger.debug(f"Persistence note: {p_err}")

                # Check type match
                sch_type = item.get("scholarship_type")
                if sch_type and intent.scholarship_type and intent.scholarship_type.lower() != "all":
                    if sch_type.lower() != intent.scholarship_type.lower():
                        continue

                # Check state match
                states = item.get("eligible_states") or []
                if states and intent.target_state:
                    if intent.target_state not in states and "All India" not in states:
                        continue

                matching_candidates.append(item)

            if matching_candidates:
                selected_scholarship = matching_candidates[0]
                selected_scholarship_id = selected_scholarship.get("scholarship_id")

        # Clean NO_RESULTS return if nothing matches (DO NOT INVENT SCH-GOV-XX-01)
        if not selected_scholarship or not selected_scholarship_id:
            proof = self._fetch_proof_of_non_execution()
            return AgentRunSummary(
                intent_id=intent.intent_id,
                user_id=intent.user_id,
                user_name=intent.user_name,
                status="NO_RESULTS",
                total_steps=0,
                completed_steps=0,
                blocked_steps=0,
                gemini_reasoning="No scholarships matching specified criteria were discovered on live sources.",
                step_results=[],
                proof_of_non_execution=proof,
            )

        selected_scholarship_type = (
            selected_scholarship.get("scholarship_type")
            or intent.scholarship_type
        )
        selected_scholarship_state = (
            intent.target_state
            or (selected_scholarship.get("eligible_states", ["All India"])[0] if selected_scholarship.get("eligible_states") else "All India")
        )

        # =====================================================
        # 2. CREATE EXECUTION PLAN
        # =====================================================
        plan = self.planner.create_execution_plan(
            intent,
            force_out_of_scope_target=simulate_out_of_scope_violation,
            scholarship_id=selected_scholarship_id,
            scholarship_type=selected_scholarship_type,
            scholarship_state=selected_scholarship_state,
        )

        # =====================================================
        # 3. CAPTURE PLAN WITH ARMORIQ
        # =====================================================
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        captured_plan = self.armoriq.capture_plan(
            llm=gemini_model,
            prompt=intent.raw_prompt,
            plan=plan.model_dump() if hasattr(plan, "model_dump") else plan.dict(),
        )

        # =====================================================
        # 4. MINT INTENT TOKEN ONCE & REUSE
        # =====================================================
        telemetry = self.armoriq.get_intent_token_details(
            captured_plan,
            validity_seconds=300,
        )
        intent_token = telemetry.get("token") or telemetry.get("token_string") or telemetry.get("token_id")
        token_string = telemetry.get("token_string") or getattr(intent_token, "token_id", None) or str(intent_token)

        # =====================================================
        # 5. EXECUTE PLAN UP TO APPROVAL GATE
        # =====================================================
        step_results: List[WorkflowStepResult] = []
        completed_count = 0
        blocked_count = 0
        application_id = None

        for step in plan.steps:
            action = step.action
            inputs = dict(step.inputs)

            # If human approval is required, pause before submit_application
            if action == "submit_application" and intent.requires_human_approval_before_submit and not simulate_out_of_scope_violation:
                # Do NOT auto-submit. Return AWAITING_APPROVAL with draft details.
                break

            try:
                # ArmorIQ Governance Check
                governance_res = self.armoriq.invoke(
                    mcp=step.tool,
                    action=action,
                    intent_token=intent_token,
                    params=inputs,
                    user_email=f"{intent.user_id}@scholarshield.local",
                )

                armoriq_decision = governance_res.get("decision", "BLOCK")

                if armoriq_decision != "ALLOW":
                    blocked_count += 1
                    step_results.append(
                        WorkflowStepResult(
                            step_id=step.step_id,
                            action=action,
                            status="BLOCKED",
                            armoriq_decision=armoriq_decision,
                            executed=False,
                            details={
                                "mcp_invoked": False,
                                "protected_action_executed": False,
                                "inputs": inputs,
                                "reason": governance_res.get("error", "Action blocked by ArmorIQ policy."),
                            },
                            error_message=governance_res.get("error"),
                        )
                    )
                    # Policy violation stops further workflow execution
                    break

                # Action Authorized: Execute MCP tool in-process with defense-in-depth
                tool_out = None
                if action == "search_scholarships":
                    if hasattr(self.tools, "search_scholarships"):
                        tool_out = self.tools.search_scholarships(
                            scholarship_type=inputs.get("scholarship_type"),
                            state=inputs.get("state"),
                        )
                    else:
                        tool_out = {"tool": "search_scholarships", "status": "completed"}
                elif action == "check_eligibility":
                    if hasattr(self.tools, "check_eligibility"):
                        tool_out = self.tools.check_eligibility(
                            student_id=inputs["student_id"],
                            scholarship_id=inputs["scholarship_id"],
                        )
                    # If simulate_missing_document was requested under test harness
                    if simulate_missing_document and tool_out and "result" in tool_out:
                        tool_out["result"]["is_eligible"] = False
                        tool_out["result"]["action_required"] = "DEMAND_DOCUMENT"
                        tool_out["result"]["missing_documents"] = ["income_certificate.pdf"]
                elif action == "prepare_application":
                    tool_out = self.tools.prepare_application(
                        student_id=inputs["student_id"],
                        scholarship_id=inputs["scholarship_id"],
                    )
                    if tool_out and "draft" in tool_out:
                        application_id = tool_out["draft"].get("application_id")
                    elif tool_out:
                        application_id = tool_out.get("application_id") or tool_out.get("draft_id")
                elif action == "submit_application":
                    # Defense-in-depth: ensure prior eligibility check succeeded
                    eligible = False
                    for previous in step_results:
                        if previous.action == "check_eligibility":
                            res_dict = previous.details.get("result") or {}
                            inner = res_dict.get("result") or res_dict
                            if inner.get("is_eligible") is True or inner.get("verdict") == "eligible":
                                eligible = True
                            break
                    if not eligible:
                        raise IntentMismatchException(
                            "Cannot submit application: eligibility check was not passed or portal is unavailable."
                        )

                    tool_out = self.tools.submit_application(
                        student_id=inputs["student_id"],
                        scholarship_id=inputs["scholarship_id"],
                        intent_token=token_string or str(intent_token),
                        armoriq_decision="ALLOW",
                    )

                completed_count += 1
                step_results.append(
                    WorkflowStepResult(
                        step_id=step.step_id,
                        action=action,
                        status="COMPLETED",
                        armoriq_decision="ALLOW",
                        executed=True,
                        details={
                            "mcp_invoked": True,
                            "inputs": inputs,
                            "result": tool_out,
                        },
                    )
                )

            except Exception as exc:
                blocked_count += 1
                step_results.append(
                    WorkflowStepResult(
                        step_id=step.step_id,
                        action=action,
                        status="BLOCKED" if isinstance(exc, (IntentMismatchException, ArmorIQException, PermissionError)) else "FAILED",
                        armoriq_decision="BLOCK",
                        executed=False,
                        details={"inputs": inputs},
                        error_message=str(exc),
                    )
                )
                break

        overall_status = "COMPLETED"
        if blocked_count > 0:
            overall_status = "BLOCKED"
        elif intent.requires_human_approval_before_submit and not simulate_out_of_scope_violation:
            overall_status = "AWAITING_APPROVAL"

        proof = self._fetch_proof_of_non_execution()

        return AgentRunSummary(
            intent_id=intent.intent_id,
            user_id=intent.user_id,
            user_name=intent.user_name,
            status=overall_status,
            total_steps=len(plan.steps),
            completed_steps=completed_count,
            blocked_steps=blocked_count,
            intent_token=token_string,
            application_id=application_id,
            selected_scholarship_id=selected_scholarship_id,
            gemini_reasoning=plan.gemini_reasoning,
            armoriq_telemetry=telemetry,
            step_results=step_results,
            proof_of_non_execution=proof,
        )

    def _fetch_proof_of_non_execution(self) -> Dict[str, Any]:
        """Fetches proof of non-execution directly or via portal endpoint."""
        try:
            from mock_portal.routes import get_proof_of_non_execution as local_proof
            return local_proof()
        except Exception:
            portal_url = os.getenv("PORTAL_BASE_URL", "http://127.0.0.1:8000")
            try:
                with httpx.Client(timeout=2.0) as http_client:
                    resp = http_client.get(f"{portal_url}/api/proof-of-non-execution")
                    if resp.status_code == 200:
                        return resp.json()
            except Exception as e:
                return {
                    "proof_valid": False,
                    "note": "Proof endpoint unavailable.",
                    "error": str(e)
                }
        return {"proof_valid": False, "note": "Proof unavailable"}