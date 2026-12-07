import logging
import datetime
import urllib.parse
from typing import List, Optional, Dict, Any

from app.scholarship.models import ScholarshipItem, StudentProfile, EligibilityResult, CriterionEvaluation
from app.scholarship.sources.base import BaseScholarshipSource
from app.tools.live_web_search import LiveWebScholarshipSearchTool

logger = logging.getLogger("buddy4study_source")


class Buddy4StudySource(BaseScholarshipSource):
    """
    Buddy4Study Source Adapter.
    In production, performs live search against buddy4study.com with strict provenance.
    Accepts an injected catalogue only in test environments.
    """

    @property
    def source_name(self) -> str:
        return "Buddy4Study"

    @property
    def source_base_url(self) -> str:
        return "https://www.buddy4study.com"

    _default_test_catalogue: List[ScholarshipItem] = []

    def __init__(self, catalogue: Optional[List[ScholarshipItem]] = None):
        if catalogue is not None:
            self._catalogue = catalogue
        elif getattr(Buddy4StudySource, "_default_test_catalogue", None):
            self._catalogue = list(Buddy4StudySource._default_test_catalogue)
        else:
            self._catalogue = []
        self._search_tool = LiveWebScholarshipSearchTool()

    def is_available(self) -> bool:
        return True

    def search_scholarships(
        self,
        query: Optional[str] = None,
        scholarship_type: Optional[str] = None,
        state: Optional[str] = None,
        field: Optional[str] = None
    ) -> List[ScholarshipItem]:
        # If test catalogue was injected, filter that catalogue (used in unit tests)
        if self._catalogue:
            results = []
            for item in self._catalogue:
                if scholarship_type and scholarship_type.lower() != "all":
                    if item.scholarship_type and item.scholarship_type.lower() != scholarship_type.lower():
                        continue
                if state and item.eligible_states:
                    if "All India" not in item.eligible_states and state not in item.eligible_states:
                        continue
                if field and item.eligible_fields:
                    if not any(field.lower() in ef.lower() for ef in item.eligible_fields):
                        continue
                results.append(item)
            return results

        # Live web discovery targeted at active scholarship portals (without site: operator for DDGS reliability)
        type_tok = scholarship_type if scholarship_type and scholarship_type.lower() != "all" else ""
        if query:
            search_q = f"{query} buddy4study" if (not type_tok or type_tok.lower() == "private") and "buddy4study" not in query.lower() else query
        else:
            search_q = " ".join(p for p in ["buddy4study", type_tok, field, state, "scholarship"] if p).strip()
        raw_items = self._search_tool.search_live_web(
            query=search_q,
            state=state,
            field=field,
            scholarship_type=scholarship_type or "all"
        )

        results = []
        for r in raw_items:
            url = r.get("source_url", "")
            src = r.get("source_name", "")
            if "buddy4study.com" in url or "buddy4study" in src.lower():
                r["source_name"] = "Buddy4Study"
                r["source"] = "Buddy4Study"
                if not r.get("scholarship_type"):
                    r["scholarship_type"] = "private"
                if scholarship_type and scholarship_type.lower() != "all":
                    if r["scholarship_type"].lower() != scholarship_type.lower():
                        continue
                results.append(ScholarshipItem(**r))

        return results

    def get_scholarship_details(self, scholarship_id: str) -> Optional[ScholarshipItem]:
        for item in self._catalogue:
            if item.scholarship_id == scholarship_id:
                return item
        return None

    def check_eligibility(
        self,
        student: StudentProfile,
        scholarship: ScholarshipItem
    ) -> EligibilityResult:
        criteria: Dict[str, CriterionEvaluation] = {}
        reasons = []

        # 1. State
        if not scholarship.eligible_states:
            criteria["state"] = CriterionEvaluation(
                criterion="state", status="unknown", reason="No state restrictions stated on source."
            )
        elif not student.state:
            criteria["state"] = CriterionEvaluation(
                criterion="state", status="unknown", reason="Student state not set."
            )
        elif "All India" in scholarship.eligible_states or student.state in scholarship.eligible_states:
            criteria["state"] = CriterionEvaluation(
                criterion="state", status="pass", reason=f"State '{student.state}' eligible."
            )
        else:
            msg = f"State mismatch: Student {student.state} not in {scholarship.eligible_states}"
            criteria["state"] = CriterionEvaluation(
                criterion="state", status="fail", reason=msg
            )
            reasons.append(msg)

        # 2. Income
        if scholarship.income_limit is None:
            criteria["income"] = CriterionEvaluation(
                criterion="income", status="unknown", reason="No income limit stated on source."
            )
        elif student.annual_income is None:
            criteria["income"] = CriterionEvaluation(
                criterion="income", status="unknown", reason="Student income not set."
            )
        elif student.annual_income <= scholarship.income_limit:
            criteria["income"] = CriterionEvaluation(
                criterion="income", status="pass", reason="Income within limit."
            )
        else:
            msg = f"Income limit exceeded: Student income ₹{student.annual_income} > Limit ₹{scholarship.income_limit}"
            criteria["income"] = CriterionEvaluation(
                criterion="income", status="fail", reason=msg
            )
            reasons.append(msg)

        # 3. Field
        if not scholarship.eligible_fields:
            criteria["field"] = CriterionEvaluation(
                criterion="field", status="unknown", reason="No field restrictions stated."
            )
        elif not student.education:
            criteria["field"] = CriterionEvaluation(
                criterion="field", status="unknown", reason="Student education field not set."
            )
        elif any(ef.lower() in student.education.lower() for ef in scholarship.eligible_fields):
            criteria["field"] = CriterionEvaluation(
                criterion="field", status="pass", reason="Field matches eligible fields."
            )
        else:
            msg = f"Field mismatch: Student {student.education} not in {scholarship.eligible_fields}"
            criteria["field"] = CriterionEvaluation(
                criterion="field", status="fail", reason=msg
            )
            reasons.append(msg)

        # 4. CGPA
        if scholarship.min_cgpa is None:
            criteria["cgpa"] = CriterionEvaluation(
                criterion="cgpa", status="unknown", reason="No CGPA cutoff stated."
            )
        elif student.cgpa is None:
            criteria["cgpa"] = CriterionEvaluation(
                criterion="cgpa", status="unknown", reason="Student CGPA not set."
            )
        elif student.cgpa >= scholarship.min_cgpa:
            criteria["cgpa"] = CriterionEvaluation(
                criterion="cgpa", status="pass", reason="CGPA meets cutoff."
            )
        else:
            msg = f"CGPA below cutoff: Student {student.cgpa} < Minimum {scholarship.min_cgpa}"
            criteria["cgpa"] = CriterionEvaluation(
                criterion="cgpa", status="fail", reason=msg
            )
            reasons.append(msg)

        has_fail = any(c.status == "fail" for c in criteria.values())
        has_unknown = any(c.status == "unknown" for c in criteria.values())

        if has_fail:
            verdict = "ineligible"
            is_eligible = False
        elif has_unknown:
            verdict = "needs_verification"
            is_eligible = False
        else:
            verdict = "eligible"
            is_eligible = True

        return EligibilityResult(
            student_id=student.student_id,
            scholarship_id=scholarship.scholarship_id,
            scholarship_name=scholarship.name,
            scholarship_type=scholarship.scholarship_type,
            verdict=verdict,
            is_eligible=is_eligible,
            criteria=criteria,
            rejection_reasons=reasons
        )
