from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class StudentProfile(BaseModel):
    student_id: str
    name: str
    education: Optional[str] = None
    state: Optional[str] = None
    annual_income: Optional[int] = None
    category: Optional[str] = None
    cgpa: Optional[float] = None
    documents: List[str] = Field(default_factory=list)

class ScholarshipItem(BaseModel):
    scholarship_id: str
    name: str
    scholarship_type: Optional[str] = None  # "government" or "private"
    eligible_states: Optional[List[str]] = None
    eligible_fields: Optional[List[str]] = None
    income_limit: Optional[int] = None
    min_cgpa: Optional[float] = None
    amount: Optional[int] = None
    deadline: Optional[str] = None
    required_documents: Optional[List[str]] = None
    
    # Provenance fields (mandatory per Rule 2)
    source_name: Optional[str] = None
    source: Optional[str] = None
    source_url: Optional[str] = None
    apply_url: Optional[str] = None
    provider: Optional[str] = None
    description: Optional[str] = None
    fetched_at: Optional[str] = None
    last_checked: Optional[str] = None
    evidence: Optional[Dict[str, Optional[str]]] = None
    criteria_flags: Optional[Dict[str, str]] = None
    deadline_passed: Optional[bool] = None

    def model_post_init(self, __context: Any) -> None:
        if self.source_name and not self.source:
            self.source = self.source_name
        elif self.source and not self.source_name:
            self.source_name = self.source

class CriterionEvaluation(BaseModel):
    criterion: str
    status: str  # "pass", "fail", "unknown"
    reason: str
    evidence: Optional[str] = None

class EligibilityResult(BaseModel):
    student_id: str
    scholarship_id: str
    scholarship_name: str
    scholarship_type: Optional[str] = None
    verdict: str = "needs_verification"  # "eligible", "ineligible", "needs_verification"
    is_eligible: bool = False
    criteria: Dict[str, CriterionEvaluation] = Field(default_factory=dict)
    missing_documents: List[str] = Field(default_factory=list)
    rejection_reasons: List[str] = Field(default_factory=list)
    action_required: str = "NONE"

class ApplicationRecord(BaseModel):
    application_id: str
    student_id: str
    scholarship_id: str
    status: str  # "DRAFT", "PREPARED", "SUBMITTED", "BLOCKED"
    intent_token: Optional[str] = None
    applied_at: str
    rejection_reason: Optional[str] = None
