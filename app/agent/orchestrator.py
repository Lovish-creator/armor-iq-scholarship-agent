import os
import datetime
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

_ALL_INDIA_TOKENS = {"all india", "pan india", "national", "india", "all states", "any state"}


def _state_in_list(target_state: str, states: List[str]) -> bool:
    t_low = target_state.strip().lower()
    s_lows = [str(s).strip().lower() for s in states if s]
    if any(alias in s_lows for alias in _ALL_INDIA_TOKENS):
        return True
    return t_low in s_lows


def _score_candidate(item: Dict[str, Any], intent: StudentIntent, today_iso: str) -> tuple:
    score = 0
    deadline = item.get("deadline")
    if isinstance(deadline, str) and len(deadline) >= 10:
        if deadline[:10] >= today_iso:
            score += 100
        else:
            score -= 100
    else:
        score += 20

    fields = item.get("eligible_fields") or []
    if fields and intent.target_field:
        t_low = intent.target_field.strip().lower()
        if any(t_low in str(f).lower() or str(f).lower() in t_low or str(f).lower() in ("all", "any") for f in fields):
            score += 25

    flags = item.get("criteria_flags") or {}
    inc = item.get("income_limit")
    if inc is not None:
        score += 15
        if intent.annual_income is not None:
            score += 10 if intent.annual_income <= inc else -50
    elif flags.get("income_limit") == "not_required":
        score += 20

    cgpa = item.get("min_cgpa")
    if cgpa is not None:
        score += 15
        if intent.cgpa is not None:
            score += 10 if intent.cgpa >= cgpa else -50
    elif flags.get("min_cgpa") == "not_required":
        score += 20

    if item.get("required_documents"):
        score += 10
    apply_u = item.get("apply_url") or ""
    src_u = item.get("source_url") or ""
    if apply_u:
        score += 25 if apply_u != src_u else 10
    if src_u:
        score += 5
        if "/article/" in src_u.lower() or "/blog/" in src_u.lower():
            score -= 30
    return (score,)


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
        matching_candidates: List[Dict[str, Any]] = []
        if not selected_scholarship:
            discovered = []
            try:
                try:
                    service_results = self.tools.service.search_scholarships(
                        scholarship_type=intent.scholarship_type,
                        state=intent.target_state,
                        query=intent.raw_prompt,
                        field=intent.target_field,
                    )
                except TypeError:
                    service_results = self.tools.service.search_scholarships(
                        scholarship_type=intent.scholarship_type,
                        state=intent.target_state,
                    )
                for itm in service_results:
                    discovered.append(itm.model_dump() if hasattr(itm, "model_dump") else itm.dict())
            except Exception as svc_err:
                logger.warning(f"Service scholarship search note: {svc_err}")

            def _filter_and_persist(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
                matched: List[Dict[str, Any]] = []
                seen_ids = set()
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    sid = item.get("scholarship_id")
                    if sid in seen_ids:
                        continue
                    if sid:
                        seen_ids.add(sid)

                    # Persist discovered scholarship in portal DB with real provenance
                    try:
                        persist_scholarship_record(item)
                    except Exception as p_err:
                        logger.debug(f"Persistence note: {p_err}")

                    # Check type match strictly
                    sch_type = item.get("scholarship_type")
                    if sch_type and intent.scholarship_type and intent.scholarship_type.lower() != "all":
                        if sch_type.lower() != intent.scholarship_type.lower():
                            continue

                    # Check state match case-insensitively
                    states = item.get("eligible_states") or []
                    if states and intent.target_state:
                        if not _state_in_list(intent.target_state, states):
                            continue

                    matched.append(item)
                return matched

            matching_candidates = _filter_and_persist(discovered)
            has_live_b4s = any(
                getattr(s, "source_name", "") == "Buddy4Study" and not getattr(s, "_catalogue", None)
                for s in getattr(getattr(self.tools, "service", None), "sources", [])
            )

            if not matching_candidates and not has_live_b4s:
                try:
                    live_discovered = self.web_search_tool.search_live_web(
                        query=intent.raw_prompt,
                        state=intent.target_state,
                        field=intent.target_field,
                        scholarship_type=intent.scholarship_type,
                    )
                    matching_candidates = _filter_and_persist(live_discovered)
                except Exception as exc:
                    logger.warning(f"Live scholarship search failed: {exc}")

            if matching_candidates:
                today_iso = datetime.date.today().isoformat()
                ranked = sorted(
                    enumerate(matching_candidates),
                    key=lambda pair: (_score_candidate(pair[1], intent, today_iso), -pair[0]),
                    reverse=True,
                )
                matching_candidates = [pair[1] for pair in ranked]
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

        intent_type_low = (intent.scholarship_type or "government").lower()
        cand_type = selected_scholarship.get("scholarship_type")
        if intent_type_low == "all":
            selected_scholarship_type = cand_type or "government"
        else:
            selected_scholarship_type = intent.scholarship_type
        step_scholarship_type = cand_type or selected_scholarship_type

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
        if not simulate_out_of_scope_violation and step_scholarship_type:
            for st_step in plan.steps:
                if st_step.action == "submit_application":
                    st_step.inputs["scholarship_type"] = step_scholarship_type

        # =====================================================
        # 3. CAPTURE PLAN WITH ARMORIQ
        # =====================================================
        gemini_model = getattr(self.planner, "last_model_used", None) or os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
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

        def _is_prior_eligible() -> tuple:
            for previous in step_results:
                if previous.action == "check_eligibility":
                    res_dict = previous.details.get("result") or {}
                    inner = res_dict.get("result") or res_dict
                    is_elig = (inner.get("is_eligible") is True and inner.get("verdict", "eligible") == "eligible")
                    return is_elig, inner.get("verdict", "unknown")
            return False, "not_checked"

        for step in plan.steps:
            action = step.action
            inputs = dict(step.inputs)

            # Fail-closed before pause or submit if eligibility did not pass
            if action == "submit_application" and not simulate_out_of_scope_violation:
                eligible_ok, prior_verdict = _is_prior_eligible()
                if not eligible_ok:
                    blocked_count += 1
                    step_results.append(
                        WorkflowStepResult(
                            step_id=step.step_id,
                            action=action,
                            status="BLOCKED",
                            armoriq_decision="BLOCK",
                            executed=False,
                            details={
                                "mcp_invoked": False,
                                "protected_action_executed": False,
                                "inputs": inputs,
                                "reason": f"Cannot submit application: eligibility verdict is '{prior_verdict}' (not 'eligible').",
                            },
                            error_message=f"Cannot submit application: eligibility verdict is '{prior_verdict}' (not 'eligible').",
                        )
                    )
                    break

                # If human approval is required, pause before submit_application
                if intent.requires_human_approval_before_submit:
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

        candidates_pool = matching_candidates[:10] if matching_candidates else ([selected_scholarship] if selected_scholarship else [])
        discovered_summary = [
            {
                "scholarship_id": c.get("scholarship_id"),
                "name": c.get("name"),
                "provider": c.get("provider"),
                "scholarship_type": c.get("scholarship_type"),
                "amount": c.get("amount"),
                "deadline": c.get("deadline"),
                "source_name": c.get("source_name"),
                "source_url": c.get("source_url"),
                "apply_url": c.get("apply_url"),
                "eligible_states": c.get("eligible_states"),
                "eligible_fields": c.get("eligible_fields"),
            }
            for c in candidates_pool if isinstance(c, dict)
        ]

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
            selected_scholarship_name=selected_scholarship.get("name"),
            selected_scholarship_url=selected_scholarship.get("source_url"),
            selected_apply_url=selected_scholarship.get("apply_url"),
            discovered_scholarships=discovered_summary,
            mode=telemetry.get("mode") or telemetry.get("operational_mode"),
            token_provider=telemetry.get("token_provider"),
            llm_model=gemini_model,
            plan_id=telemetry.get("plan_id"),
            merkle_root_hash=telemetry.get("merkle_root_hash"),
            ecdsa_signature=telemetry.get("ecdsa_signature"),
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