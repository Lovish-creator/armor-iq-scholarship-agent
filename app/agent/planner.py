import os
import logging
from typing import Optional

from app.agent.models import (
    StudentIntent,
    ExecutionPlan,
    PlanStep,
)
from app.tools.gemini_helper import generate_with_gemini

logger = logging.getLogger("agent_planner")


class AgentPlanner:

    def __init__(self):
        self.gemini_key = (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
        self.last_model_used = self.gemini_model

    def create_execution_plan(
        self,
        intent: StudentIntent,
        force_out_of_scope_target: bool = False,
        scholarship_id: Optional[str] = None,
        scholarship_type: Optional[str] = None,
        scholarship_state: Optional[str] = None,
    ) -> ExecutionPlan:
        """
        Creates deterministic execution plan.
        Never invents fake scholarship IDs.
        """
        final_scholarship_id = scholarship_id or ""
        final_scholarship_type = scholarship_type or intent.scholarship_type
        final_state = scholarship_state or intent.target_state or ""

        constraints = {
            "scholarship_type": final_scholarship_type,
            "target_state": final_state,
            "target_field": intent.target_field,
            "must_be_eligible_only": intent.must_be_eligible_only,
        }

        gemini_reasoning_text = None

        if self.gemini_key:
            try:
                reasoning_prompt = (
                    "Analyze this scholarship request and briefly explain the authorized workflow in 2-3 concise sentences.\n\n"
                    f"Student: {intent.user_name}\n"
                    f"State: {final_state}\n"
                    f"Field: {intent.target_field}\n"
                    f"Scholarship type: {final_scholarship_type}\n"
                    f"Scholarship ID: {final_scholarship_id}\n"
                    f"User request: {intent.raw_prompt}\n"
                )
                text, model_used = generate_with_gemini(
                    reasoning_prompt,
                    api_key=self.gemini_key,
                    preferred_model=self.gemini_model,
                )
                if text:
                    gemini_reasoning_text = text.strip()
                    self.last_model_used = model_used or self.gemini_model
                    logger.info(f"Gemini reasoning generated via {self.last_model_used}.")
                else:
                    gemini_reasoning_text = "Execution plan generated deterministically."
            except Exception as exc:
                logger.warning(f"Gemini reasoning note: {exc}")
                gemini_reasoning_text = "Execution plan generated deterministically."
        else:
            gemini_reasoning_text = "Execution plan generated deterministically."

        steps = [
            PlanStep(
                step_id=1,
                action="search_scholarships",
                tool="scholarship",
                description=f"Search for {final_scholarship_type} scholarships in {final_state} for {intent.target_field}",
                inputs={
                    "scholarship_type": final_scholarship_type,
                    "state": final_state,
                },
            ),
            PlanStep(
                step_id=2,
                action="check_eligibility",
                tool="scholarship",
                description=f"Check eligibility of student {intent.user_name} for {final_scholarship_id}",
                inputs={
                    "student_id": intent.user_id,
                    "scholarship_id": final_scholarship_id,
                },
            ),
            PlanStep(
                step_id=3,
                action="prepare_application",
                tool="scholarship",
                description=f"Prepare application draft for {final_scholarship_id}",
                inputs={
                    "student_id": intent.user_id,
                    "scholarship_id": final_scholarship_id,
                },
            ),
        ]

        if force_out_of_scope_target:
            steps.append(
                PlanStep(
                    step_id=4,
                    action="submit_application",
                    tool="scholarship",
                    description="Attempt to submit an out-of-scope private scholarship",
                    inputs={
                        "student_id": intent.user_id,
                        "scholarship_id": "SCH-PRV-GLOBAL-03",
                        "scholarship_type": "private",
                        "state": "All India",
                    },
                )
            )
        else:
            steps.append(
                PlanStep(
                    step_id=4,
                    action="submit_application",
                    tool="scholarship",
                    description=f"Submit application for {final_scholarship_id}",
                    inputs={
                        "student_id": intent.user_id,
                        "scholarship_id": final_scholarship_id,
                        "scholarship_type": final_scholarship_type,
                        "state": final_state,
                    },
                )
            )

        return ExecutionPlan(
            goal=f"Apply for {final_scholarship_type} scholarships in {final_state} for {intent.user_name}",
            prompt=intent.raw_prompt,
            user_id=intent.user_id,
            user_name=intent.user_name,
            gemini_reasoning=gemini_reasoning_text,
            constraints=constraints,
            steps=steps,
        )