from typing import Any, Dict
from app.armoriq.errors import IntentMismatchException


class FakeArmorIQShim:
    """A simple, explicit test double for ArmorIQ used only in unit tests.

    This shim is NOT a substitute for the real SDK. It implements a
    minimal, deterministic behavior for ALLOW vs BLOCK decisions so
    tests can verify control-flow without contacting external services.
    """

    def __init__(self):
        self.plan_counter = 0

    def capture_plan(self, llm: str, prompt: str, plan: Dict[str, Any]):
        self.plan_counter += 1
        return type("Plan", (), {"raw_sdk_obj": {"plan": plan}, "plan_id": f"plan_test_{self.plan_counter}", "plan": plan})()

    def get_intent_token(self, plan_capture: Any, validity_seconds: int = 300):
        return f"armoriq_intent_test_{getattr(plan_capture, 'plan_id', 'x')}"

    def get_intent_token_details(self, plan_capture: Any, validity_seconds: int = 300):
        token = self.get_intent_token(plan_capture, validity_seconds=validity_seconds)
        return {
            "token": token,
            "token_string": token,
            "token_id": f"intent_test_{getattr(plan_capture, 'plan_id', 'x')}",
            "api_key_used": False,
            "provider": "TEST_SHIM",
            "raw": {"token": token},
        }

    def invoke(self, mcp: str = None, action: str = None, intent_token: str = None, params: Dict[str, Any] = None, user_email: str = None):
        scholarship_id = (params or {}).get("scholarship_id")
        scholarship_type = (params or {}).get("scholarship_type")

        if scholarship_type == "private" or (scholarship_id and "PRV" in scholarship_id):
            raise IntentMismatchException("ARMORIQ INTENT VIOLATION: out-of-scope target detected")

        return {"decision": "ALLOW", "status": "success", "verified": True}

    def verify_intent_token(self, intent_token: str, mcp: str = None, expected_action: str = None, params: Dict[str, Any] = None):
        if not intent_token or "armoriq_intent_test" not in str(intent_token):
            raise IntentMismatchException("Invalid or unverifiable intent token")

        scholarship_id = (params or {}).get("scholarship_id")
        scholarship_type = (params or {}).get("scholarship_type")

        if scholarship_type == "private" or (scholarship_id and "PRV" in scholarship_id):
            raise IntentMismatchException("ARMORIQ INTENT VIOLATION: out-of-scope target detected")

        return {"decision": "ALLOW", "provider": "TEST_SHIM"}
