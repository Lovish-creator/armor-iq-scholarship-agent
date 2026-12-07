from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional


class StudentIntent(BaseModel):
    intent_id: str
    user_id: str = "student-user"
    user_name: str = "Student"
    raw_prompt: str
    scholarship_type: str = "government"  # "government", "private", "all"
    target_state: Optional[str] = None
    target_field: Optional[str] = "Engineering"
    annual_income: Optional[int] = None
    category: Optional[str] = None
    cgpa: Optional[float] = None
    scholarship_id: Optional[str] = None
    must_be_eligible_only: bool = True
    requires_human_approval_before_submit: bool = True


class PlanStep(BaseModel):
    step_id: int
    action: str
    tool: str
    description: str
    inputs: Dict[str, Any]


class ExecutionPlan(BaseModel):
    goal: str
    prompt: str
    user_id: str = "student-user"
    user_name: str = "Student"
    gemini_reasoning: Optional[str] = None
    constraints: Dict[str, Any]
    steps: List[PlanStep]


class WorkflowStepResult(BaseModel):
    step_id: int
    action: str
    status: str  # "COMPLETED", "BLOCKED", "FAILED"
    armoriq_decision: str  # "ALLOW", "BLOCK", "HOLD"
    executed: bool
    details: Dict[str, Any]
    error_message: Optional[str] = None


class AgentRunSummary(BaseModel):
    intent_id: str
    user_id: str
    user_name: str
    status: str  # "COMPLETED", "AWAITING_APPROVAL", "NO_RESULTS", "BLOCKED", "FAILED"
    total_steps: int
    completed_steps: int
    blocked_steps: int
    intent_token: Optional[str] = None
    application_id: Optional[str] = None
    selected_scholarship_id: Optional[str] = None
    selected_scholarship_name: Optional[str] = None
    selected_scholarship_url: Optional[str] = None
    selected_apply_url: Optional[str] = None
    discovered_scholarships: List[Dict[str, Any]] = Field(default_factory=list)
    mode: Optional[str] = None
    token_provider: Optional[str] = None
    llm_model: Optional[str] = None
    plan_id: Optional[str] = None
    merkle_root_hash: Optional[str] = None
    ecdsa_signature: Optional[str] = None
    gemini_reasoning: Optional[str] = None
    armoriq_telemetry: Optional[Dict[str, Any]] = None
    step_results: List[WorkflowStepResult]
    proof_of_non_execution: Dict[str, Any]
