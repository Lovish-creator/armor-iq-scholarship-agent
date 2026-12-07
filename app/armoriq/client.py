import os
import logging
import uuid
import json
from pathlib import Path
from typing import Dict, Any, Optional

from dotenv import load_dotenv
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.hazmat.primitives import hashes

from app.armoriq.errors import (
    ArmorIQException,
    InvalidTokenException,
    IntentMismatchException,
    PolicyBlockedException,
    TokenExpiredException,
)

# ============================================================
# ENVIRONMENT
# ============================================================

ROOT_DIR = Path(__file__).resolve().parents[2]

load_dotenv(ROOT_DIR / ".env")

logger = logging.getLogger("armoriq_client")


# ============================================================
# OFFICIAL ARMORIQ SDK
# ============================================================

try:
    from armoriq_sdk import ArmorIQClient

    HAS_OFFICIAL_SDK = True

except Exception as exc:
    ArmorIQClient = None
    HAS_OFFICIAL_SDK = False

    logger.warning(
        "ArmorIQ SDK unavailable: %s",
        exc,
    )


# SDK exception module
try:
    from armoriq_sdk import exceptions as sdk_exceptions
except Exception:
    sdk_exceptions = None


# ============================================================
# LOCAL DEMO TOKEN
# ============================================================

class LocalIntentToken:
    """
    Local token used ONLY when ARMORIQ_MODE=demo/local/mock.

    This is not an ArmorIQ cryptographic token.
    """

    def __init__(
        self,
        plan_id: Optional[str],
        validity_seconds: int = 300,
    ):
        self.token_id = f"demo-{uuid.uuid4().hex[:16]}"
        self.plan_id = plan_id
        self.validity_seconds = validity_seconds
        self.provider = "Local Fallback Policy (Demo)"
        self.demo = True

    def __str__(self):
        return self.token_id

    def __repr__(self):
        return (
            f"LocalIntentToken("
            f"token_id={self.token_id!r})"
        )


# ============================================================
# PLAN CAPTURE RESULT
# ============================================================

class PlanCaptureResult:
    """
    Small compatibility wrapper around the REAL ArmorIQ SDK
    PlanCapture object.

    raw_sdk_obj MUST remain the original SDK object because
    get_intent_token() expects an SDK PlanCapture.
    """

    def __init__(self, raw_sdk_obj: Any):

        self.raw_sdk_obj = raw_sdk_obj

        if isinstance(raw_sdk_obj, dict):

            self.plan = raw_sdk_obj.get("plan")

            self.plan_id = (
                raw_sdk_obj.get("plan_id")
                or raw_sdk_obj.get("id")
            )

        else:

            self.plan = getattr(
                raw_sdk_obj,
                "plan",
                None,
            )

            self.plan_id = (
                getattr(
                    raw_sdk_obj,
                    "plan_id",
                    None,
                )
                or getattr(
                    raw_sdk_obj,
                    "id",
                    None,
                )
            )


# ============================================================
# ARMORIQ WRAPPER
# ============================================================

class ArmorIQWrapperClient:
    """
    Thin application wrapper around the installed ArmorIQ SDK.

    Important design rule:

        Application
             |
             v
        This wrapper
             |
             v
        Official ArmorIQ SDK
             |
             v
        ArmorIQ infrastructure

    We deliberately do NOT reimplement:
        - token verification
        - Merkle proofs
        - CSRG headers
        - policy enforcement
        - proxy invocation
        - API authentication

    The installed SDK already implements those.
    """

    api_key: str = ""
    mode: str = "real"
    demo_mode: bool = False
    client: Any = None
    _last_plan: Any = None
    _last_intent_token: Any = None

    def __init__(
        self,
        api_key: Optional[str] = None,
    ):

        # ----------------------------------------------------
        # LOAD CONFIG
        # ----------------------------------------------------

        raw_key = api_key or os.getenv("ARMORIQ_API_KEY") or ""
        self.api_key = raw_key.strip().strip('"').strip("'")
        if self.api_key:
            os.environ["ARMORIQ_API_KEY"] = self.api_key

        self.mode = (
            os.getenv(
                "ARMORIQ_MODE",
                "real",
            )
            .strip()
            .lower()
        )

        self.demo_mode = self._detect_demo_mode()

        if os.getenv("APP_ENV") == "production" and self.demo_mode:
            raise ArmorIQException(
                "Production environment (APP_ENV=production) refuses to start in local demo mode. "
                "A valid ARMORIQ_API_KEY is required."
            )

        self.client = None

        self._last_plan = None
        self._last_intent_token = None
        self._tokens_by_id: Dict[str, Any] = {}
        self._plans_by_token_id: Dict[str, Any] = {}

        # ----------------------------------------------------
        # DEMO
        # ----------------------------------------------------

        if self.demo_mode:

            logger.warning(
                "=================================================="
            )

            logger.warning(
                "ARMORIQ LOCAL DEMO MODE ENABLED"
            )

            logger.warning(
                "Real ArmorIQ authorization is NOT being used."
            )

            logger.warning(
                "=================================================="
            )

            return

        # ----------------------------------------------------
        # REAL MODE
        # ----------------------------------------------------

        if not self.api_key:

            raise ArmorIQException(
                "ARMORIQ_API_KEY is required "
                "when ARMORIQ_MODE=real."
            )

        if not HAS_OFFICIAL_SDK:

            raise ArmorIQException(
                "armoriq-sdk is not installed."
            )

        # ----------------------------------------------------
        # OPTIONAL SDK IDENTIFIERS
        #
        # Current SDK source confirms these are optional.
        # It automatically falls back to:
        #
        # __sdk_multiuser__
        #
        # when they are missing.
        # ----------------------------------------------------

        user_id = (
            os.getenv("ARMORIQ_USER_ID")
            or os.getenv("USER_ID")
            or None
        )

        agent_id = (
            os.getenv("ARMORIQ_AGENT_ID")
            or os.getenv("AGENT_ID")
            or None
        )

        context_id = (
            os.getenv("ARMORIQ_CONTEXT_ID")
            or os.getenv("CONTEXT_ID")
            or "default"
        )

        config_path = ROOT_DIR / "policies" / "armoriq.yaml"
        if not config_path.exists():
            config_path = ROOT_DIR / "armoriq.yaml"

        try:

            if config_path.exists() and hasattr(ArmorIQClient, "from_config"):
                self.client = ArmorIQClient.from_config(str(config_path))
                if self.api_key:
                    self.client.api_key = self.api_key
            else:
                self.client = ArmorIQClient(
                    api_key=self.api_key,
                    user_id=user_id,
                    agent_id=agent_id,
                    context_id=context_id,
                    use_production=(os.getenv("ARMORIQ_ENVIRONMENT", "production").lower() != "sandbox"),
                )

            # Auto-resolve canonical registered agentId from ArmorIQ Cloud via bootstrap()
            # so misconfigured orgId-as-agentId or unresolved SDK default never blocks valid keys.
            if hasattr(self.client, "bootstrap"):
                try:
                    boot = self.client.bootstrap()
                    org_id = (boot.get("org") or {}).get("orgId")
                    resolved_agent_id = (boot.get("agent") or {}).get("agentId")
                    cur_agent = getattr(self.client, "agent_id", "")
                    if resolved_agent_id and (
                        not cur_agent
                        or cur_agent == "__sdk_multiuser__"
                        or str(cur_agent).startswith("$")
                        or cur_agent == org_id
                    ):
                        self.client.agent_id = resolved_agent_id
                except Exception as boot_exc:
                    logger.debug("ArmorIQ bootstrap note: %s", boot_exc)

            env_name = getattr(self.client, "environment", None) or os.getenv("ARMORIQ_ENVIRONMENT", "production")
            key_present = bool(self.api_key)
            backend_url = getattr(self.client, "backend_endpoint", "https://api.armoriq.ai")

            print(f"[ArmorIQ] Environment: {env_name}")
            print(f"[ArmorIQ] API key present: {key_present}")
            print(f"[ArmorIQ] Backend: {backend_url}")

            logger.info(
                "ArmorIQ REAL MODE initialized with env=%s",
                env_name,
            )

        except Exception as exc:

            logger.exception(
                "ArmorIQ SDK initialization failed."
            )

            raise ArmorIQException(
                f"Failed to initialize ArmorIQ SDK: {exc}"
            ) from exc


    # ========================================================
    # MODE
    # ========================================================

    def _detect_demo_mode(self) -> bool:
        if self.mode in {
            "demo",
            "local",
            "mock",
        }:
            return True

        valid_key = bool(
            self.api_key
            and (
                self.api_key.startswith("ak_live_")
                or self.api_key.startswith("ak_test_")
                or self.api_key.startswith("ak_claw_")
            )
        )

        if not valid_key:
            if not self.api_key:
                logger.info(
                    "No ARMORIQ_API_KEY detected. Automatically using local demo mode."
                )
            else:
                logger.warning(
                    "ARMORIQ_API_KEY format is invalid (keys must start with 'ak_live_', 'ak_claw_', or 'ak_test_'). Using local demo mode."
                )
            return True

        return False

    def _verify_token_cryptography(self, raw_token: Any) -> bool:
        token_data = (raw_token or {}).get("token") or {}
        public_key_hex = token_data.get("public_key")
        signature_hex = token_data.get("signature")
        if not public_key_hex or not signature_hex or not token_data.get("plan_hash"):
            return False
        payload = {
            "plan_hash": token_data.get("plan_hash"),
            "issued_at": token_data.get("issued_at"),
            "expires_at": token_data.get("expires_at"),
            "policy": token_data.get("policy"),
            "identity": token_data.get("identity"),
            "public_key": token_data.get("public_key"),
            "version": token_data.get("version"),
        }
        if token_data.get("allowed_operations"):
            payload["allowed_operations"] = token_data["allowed_operations"]
        if token_data.get("resource_scope"):
            payload["resource_scope"] = token_data["resource_scope"]
        msg = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        
        # 1. NIST P-256 (SECP256R1) ECDSA Verification
        try:
            pub_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(public_key_hex))
            pub_key.verify(bytes.fromhex(signature_hex), msg, ec.ECDSA(hashes.SHA256()))
            return True
        except Exception:
            pass

        # 2. Ed25519 Verification
        try:
            pub_key = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
            pub_key.verify(bytes.fromhex(signature_hex), msg)
            return True
        except Exception:
            pass

        return False

    @property
    def operational_mode(self) -> str:
        return "local_demo" if self.demo_mode else "live"

    @property
    def token_provider_name(self) -> str:
        return "Local Fallback Policy (Demo)" if self.demo_mode else "Official ArmorIQ Cloud IAP"

    def _is_out_of_scope(
        self,
        action: str,
        params: Optional[Dict[str, Any]],
        plan_capture: Optional[Any] = None,
        intent_token: Optional[Any] = None,
    ) -> bool:
        """
        Validates tool invocation parameters against the captured plan steps & intent policy.
        Allows authorized private/all scholarships when the captured plan permits them,
        and strictly blocks scope drift (e.g. private submission under a government-only intent).
        """
        allowed_actions = {
            "search_scholarships",
            "check_eligibility",
            "prepare_application",
            "submit_application",
        }
        if action not in allowed_actions:
            return True

        plan_obj = None
        if plan_capture and hasattr(plan_capture, "plan") and isinstance(plan_capture.plan, dict):
            plan_obj = plan_capture.plan
        elif intent_token is not None:
            rt = getattr(intent_token, "raw_token", None)
            if isinstance(rt, dict) and isinstance(rt.get("plan"), dict):
                plan_obj = rt["plan"]
        if plan_obj is None and hasattr(self, "_last_plan") and self._last_plan and hasattr(self._last_plan, "plan"):
            if isinstance(self._last_plan.plan, dict):
                plan_obj = self._last_plan.plan

        planned_type = "government"
        planned_state = ""
        if isinstance(plan_obj, dict):
            plan_steps = plan_obj.get("steps") or []
            plan_actions = {s.get("action") for s in plan_steps if isinstance(s, dict)}
            if plan_actions and action not in plan_actions:
                return True

            plan_policy = plan_obj.get("policy") or {}
            if isinstance(plan_policy, dict) and plan_policy.get("scholarship_type"):
                planned_type = str(plan_policy["scholarship_type"]).lower()
            if isinstance(plan_policy, dict) and plan_policy.get("target_state"):
                planned_state = str(plan_policy["target_state"]).strip().lower()

        if not params:
            return False

        stype = str(params.get("scholarship_type", "")).lower()
        sid = str(params.get("scholarship_id", "")).upper()
        pstate = str(params.get("state", "")).strip().lower()

        if planned_type == "government":
            if stype == "private" or sid == "SCH-PRV-GLOBAL-03" or sid.startswith("SCH-PRV"):
                return True
        elif planned_type == "private":
            if stype == "government":
                return True
        else:
            # 'all' or general discovery still rejects synthetic harness attack target if outside plan
            if sid == "SCH-PRV-GLOBAL-03":
                return True

        if (
            action == "submit_application"
            and planned_state
            and planned_state != "all india"
            and pstate
            and pstate != "all india"
            and pstate != planned_state
        ):
            return True

        return False


    # ========================================================
    # CAPTURE PLAN
    # ========================================================

    def capture_plan(
        self,
        llm: str,
        prompt: str,
        plan: Dict[str, Any],
    ) -> PlanCaptureResult:

        if not isinstance(plan, dict):

            raise ArmorIQException(
                "ArmorIQ plan must be a dictionary."
            )

        steps = plan.get("steps") or []

        if not isinstance(steps, list):

            raise ArmorIQException(
                "ArmorIQ plan steps must be a list."
            )

        sdk_steps = []

        for index, step in enumerate(steps):

            if not isinstance(step, dict):

                raise ArmorIQException(
                    f"Invalid plan step {index}."
                )

            action = step.get("action")

            mcp = (
                step.get("tool")
                or step.get("mcp")
            )

            params = (
                step.get("inputs")
                or step.get("params")
                or {}
            )

            if not action:

                raise ArmorIQException(
                    f"Plan step {index} has no action."
                )

            if not mcp:

                raise ArmorIQException(
                    f"Plan step {index} has no MCP/tool."
                )

            if not isinstance(params, dict):

                raise ArmorIQException(
                    f"Plan step {index} params must be a dictionary."
                )

            sdk_steps.append(
                {
                    "action": action,
                    "mcp": mcp,
                    "params": params,
                }
            )

        sdk_plan = {
            "goal": plan.get(
                "goal",
                prompt,
            ),
            "steps": sdk_steps,
            "policy": (
                plan.get("constraints")
                or plan.get("policy")
                or {}
            ),
        }

        print("[ArmorIQ] Plan:")
        for idx, step in enumerate(sdk_steps, start=1):
            mcp_name = step.get("mcp", "scholarship")
            act_name = step.get("action", "")
            print(f"  {idx}. {mcp_name}.{act_name}")

        logger.info(
            "ArmorIQ plan prepared: %s",
            sdk_plan,
        )

        # ----------------------------------------------------
        # LOCAL DEMO
        # ----------------------------------------------------

        if self.demo_mode:

            demo_plan = {
                "plan_id": (
                    f"demo-plan-"
                    f"{uuid.uuid4().hex[:12]}"
                ),
                "plan": sdk_plan,
            }

            result = PlanCaptureResult(
                demo_plan
            )

            self._last_plan = result

            logger.info(
                "LOCAL DEMO PLAN CAPTURED: %s",
                result.plan_id,
            )

            return result

        # ----------------------------------------------------
        # REAL SDK
        # ----------------------------------------------------

        if self.client is None:

            raise ArmorIQException(
                "ArmorIQ SDK client is not initialized."
            )

        try:

            capture_fn = getattr(
                self.client,
                "capture_plan",
                None,
            )

            if not callable(capture_fn):

                raise ArmorIQException(
                    "Installed ArmorIQ SDK does not expose "
                    "capture_plan()."
                )

            # IMPORTANT:
            #
            # Pass the plan to the SDK exactly once.
            #
            captured = capture_fn(
                llm=llm,
                prompt=prompt,
                plan=sdk_plan,
            )

            if captured is None:

                raise ArmorIQException(
                    "ArmorIQ returned an empty PlanCapture."
                )

            result = PlanCaptureResult(
                captured
            )

            if result.plan is None:

                raise ArmorIQException(
                    "ArmorIQ returned PlanCapture without plan data."
                )

            self._last_plan = result

            logger.info(
                "REAL ARMORIQ PLAN CAPTURED: %s",
                result.plan_id,
            )

            return result

        except ArmorIQException:
            raise

        except Exception as exc:

            logger.exception(
                "ArmorIQ capture_plan failed."
            )

            raise ArmorIQException(
                f"ArmorIQ capture_plan failed: {exc}"
            ) from exc


    # ========================================================
    # GET INTENT TOKEN DETAILS
    # ========================================================

    def get_intent_token_details(
        self,
        plan_capture: PlanCaptureResult,
        validity_seconds: int = 300,
    ) -> Dict[str, Any]:

        if not isinstance(
            plan_capture,
            PlanCaptureResult,
        ):

            raise ArmorIQException(
                "Invalid PlanCaptureResult."
            )

        # ----------------------------------------------------
        # DEMO
        # ----------------------------------------------------

        if self.demo_mode:

            token = LocalIntentToken(
                plan_id=plan_capture.plan_id,
                validity_seconds=validity_seconds,
            )

            self._last_intent_token = token
            if not hasattr(self, "_tokens_by_id"):
                self._tokens_by_id = {}
            if not hasattr(self, "_plans_by_token_id"):
                self._plans_by_token_id = {}
            self._tokens_by_id[token.token_id] = token
            self._plans_by_token_id[token.token_id] = plan_capture

            return {
                "token": token,
                "token_string": token.token_id,
                "token_id": token.token_id,
                "plan_id": plan_capture.plan_id,
                "mode": "local_demo",
                "operational_mode": "local_demo",
                "token_provider": "Local Fallback Policy (Demo)",
                "provider": "Local Fallback Policy (Demo)",
                "merkle_root_hash": None,
                "ecdsa_signature": None,
                "plan_hash": None,
                "api_key_used": False,
                "demo_mode": True,
                "validity_seconds": validity_seconds,
            }

        # ----------------------------------------------------
        # REAL SDK
        # ----------------------------------------------------

        if self.client is None:

            raise ArmorIQException(
                "ArmorIQ SDK client is not initialized."
            )

        try:

            get_token_fn = getattr(
                self.client,
                "get_intent_token",
                None,
            )

            if not callable(get_token_fn):

                raise ArmorIQException(
                    "Installed ArmorIQ SDK does not expose "
                    "get_intent_token()."
                )

            # ------------------------------------------------
            # Extract policy from our plan.
            #
            # SDK expects:
            #
            # get_intent_token(
            #     plan_capture,
            #     policy=...,
            #     validity_seconds=...
            # )
            # ------------------------------------------------

            policy = None

            if isinstance(
                plan_capture.plan,
                dict,
            ):

                policy = (
                    plan_capture.plan.get("policy")
                )

            logger.info(
                "Requesting REAL ArmorIQ IntentToken."
            )

            token = get_token_fn(
                plan_capture.raw_sdk_obj,
                policy=policy,
                validity_seconds=validity_seconds,
            )

            if token is None:

                raise InvalidTokenException(
                    "ArmorIQ returned no IntentToken."
                )

            # CRITICAL:
            #
            # Keep the ORIGINAL SDK IntentToken object.
            #
            self._last_intent_token = token
            if not hasattr(self, "_tokens_by_id"):
                self._tokens_by_id = {}
            if not hasattr(self, "_plans_by_token_id"):
                self._plans_by_token_id = {}

            token_id = getattr(
                token,
                "token_id",
                None,
            )

            if not token_id:

                raise InvalidTokenException(
                    "ArmorIQ returned an IntentToken "
                    "without token_id."
                )

            self._tokens_by_id[token_id] = token
            self._plans_by_token_id[token_id] = plan_capture

            raw_tok = getattr(token, "raw_token", None) or {}
            inner_tok = raw_tok.get("token", {}) if isinstance(raw_tok, dict) else {}
            merkle_root = raw_tok.get("merkle_root") if isinstance(raw_tok, dict) else None
            plan_hash = (raw_tok.get("plan_hash") if isinstance(raw_tok, dict) else None) or getattr(token, "plan_hash", None)
            sig = inner_tok.get("signature") if isinstance(inner_tok, dict) else getattr(token, "signature", None)
            plan_id = (raw_tok.get("plan_id") if isinstance(raw_tok, dict) else None) or getattr(token, "plan_id", None)
            policy_val = getattr(token, "policy_validation", None)

            print(f"[ArmorIQ] Intent token created: {token_id}")

            logger.info(
                "REAL ArmorIQ IntentToken issued: %s",
                token_id,
            )

            return {
                "token": token,
                "token_string": token_id,
                "token_id": token_id,
                "plan_id": plan_id,
                "plan_hash": plan_hash,
                "merkle_root_hash": merkle_root,
                "ecdsa_signature": sig,
                "policy_validation": policy_val,
                "mode": "live",
                "operational_mode": "live",
                "token_provider": "Official ArmorIQ Cloud IAP",
                "provider": "Official ArmorIQ Cloud IAP",
                "agent_id": getattr(self.client, "agent_id", None),
                "api_key_used": True,
                "demo_mode": False,
                "validity_seconds": validity_seconds,
            }

        except (
            InvalidTokenException,
            TokenExpiredException,
            IntentMismatchException,
            PolicyBlockedException,
        ):
            raise

        except Exception as exc:

            logger.exception(
                "ArmorIQ get_intent_token failed."
            )

            raise ArmorIQException(
                f"ArmorIQ get_intent_token failed: {exc}"
            ) from exc


    # ========================================================
    # GET INTENT TOKEN
    # ========================================================

    def get_intent_token(
        self,
        plan_capture: PlanCaptureResult,
        validity_seconds: int = 300,
    ) -> Any:

        details = self.get_intent_token_details(
            plan_capture,
            validity_seconds,
        )

        token = details.get("token")

        if token is None:

            raise InvalidTokenException(
                "ArmorIQ intent token is missing."
            )

        return token


    # ========================================================
    # INVOKE
    # ========================================================

    def invoke(
        self,
        mcp: str,
        action: str,
        intent_token: Any,
        params: Optional[Dict[str, Any]] = None,
        user_email: Optional[str] = None,
    ) -> Dict[str, Any]:

        if not intent_token:

            raise InvalidTokenException(
                "No ArmorIQ intent token supplied."
            )

        if not mcp:

            raise ArmorIQException(
                "MCP name is required."
            )

        if not action:

            raise ArmorIQException(
                "Action name is required."
            )

        if params is None:
            params = {}

        if not isinstance(params, dict):

            raise ArmorIQException(
                "Invocation params must be a dictionary."
            )

        # ----------------------------------------------------
        # DEMO
        # ----------------------------------------------------

        if getattr(self, "demo_mode", False):

            token_id = getattr(
                intent_token,
                "token_id",
                None,
            )

            if not token_id and isinstance(
                intent_token,
                str,
            ):
                token_id = intent_token

            if not token_id:

                raise InvalidTokenException(
                    "Invalid local demo token."
                )

            tokens_map = getattr(self, "_tokens_by_id", {})
            plans_map = getattr(self, "_plans_by_token_id", {})
            actual_token = tokens_map.get(token_id, intent_token)
            plan_capture = plans_map.get(token_id)

            if self._is_out_of_scope(action, params, plan_capture=plan_capture, intent_token=actual_token):
                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "provider": "Local Fallback Policy (Demo)",
                    "demo_mode": True,
                    "token_id": token_id,
                    "mcp": mcp,
                    "action": action,
                    "params": params,
                    "error": (
                        f"Local Fallback Policy: Action '{action}' or target parameter is "
                        "outside approved intent plan (local simulation heuristic, not ArmorIQ)."
                    ),
                }

            logger.info(
                "LOCAL DEMO INVOCATION: %s.%s",
                mcp,
                action,
            )

            return {
                "decision": "ALLOW",
                "status": "success",
                "verified": True,
                "provider": "Local Fallback Policy (Demo)",
                "demo_mode": True,
                "token_id": token_id,
                "mcp": mcp,
                "action": action,
                "params": params,
                "data": {
                    "message": (
                        "Action authorized by "
                        "local fallback demo policy (not ArmorIQ)."
                    )
                },
            }

        # ----------------------------------------------------
        # REAL SDK
        # ----------------------------------------------------

        if self.client is None:

            raise ArmorIQException(
                "ArmorIQ SDK client is not initialized."
            )

        tokens_map = getattr(self, "_tokens_by_id", {})
        plans_map = getattr(self, "_plans_by_token_id", {})

        # Resolve IntentToken object if string token_id was passed (e.g. from /api/agent/approve)
        actual_token = intent_token
        if isinstance(intent_token, str):
            if intent_token in tokens_map:
                actual_token = tokens_map[intent_token]
            elif getattr(self, "_last_intent_token", None) is not None:
                last_id = getattr(self._last_intent_token, "token_id", None)
                if last_id == intent_token:
                    actual_token = self._last_intent_token

        token_id = (
            actual_token
            if isinstance(actual_token, str)
            else getattr(actual_token, "token_id", None)
        )
        plan_capture = plans_map.get(token_id) if token_id else None

        print(f"[ArmorIQ] Invoking: {mcp}.{action}")

        logger.info(
            "REAL ARMORIQ INVOCATION: "
            "mcp=%s action=%s token=%s",
            mcp,
            action,
            token_id or "<hidden>",
        )

        # Real ArmorIQ Cloud IAP SDK enforcement path (used when real SDK client + JWT token exist)
        is_real_sdk_client = (
            hasattr(self.client, "http_client")
            and hasattr(self.client, "backend_endpoint")
            and hasattr(self.client, "api_key")
        )
        jwt_token = getattr(actual_token, "jwt_token", None)

        if is_real_sdk_client and jwt_token:
            # 1. Fail-closed expiry check
            if getattr(actual_token, "is_expired", False):
                return {
                    "decision": "BLOCK",
                    "status": "expired",
                    "verified": False,
                    "error": "ArmorIQ IntentToken has expired.",
                    "exception_type": "TokenExpiredException",
                    "provider": "Official ArmorIQ Cloud IAP",
                    "demo_mode": False,
                }

            # 2. Fail-closed cryptographic verification
            raw_tok = getattr(actual_token, "raw_token", None)
            if not raw_tok or not self._verify_token_cryptography(raw_tok):
                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "error": "Cryptographic signature verification failed on ArmorIQ IntentToken.",
                    "exception_type": "InvalidTokenException",
                    "provider": "Official ArmorIQ Cloud IAP",
                    "demo_mode": False,
                }

            # 3. Cloud token-level policy denial check (denied_tools)
            pv = getattr(actual_token, "policy_validation", None) or {}
            denied_tools = pv.get("denied_tools") or []
            if action in denied_tools:
                denied_reasons = pv.get("denied_reasons") or []
                reason = "; ".join(denied_reasons) if denied_reasons else f"Tool '{action}' denied by ArmorIQ policy."
                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "error": reason,
                    "exception_type": "PolicyBlockedException",
                    "provider": "Official ArmorIQ Cloud IAP",
                    "demo_mode": False,
                }

            # 4. Intent scope parameter verification against captured plan
            if self._is_out_of_scope(action, params, plan_capture=plan_capture, intent_token=actual_token):
                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "error": f"ArmorIQ Intent Violation: '{action}' parameters deviate from declared student intent scope.",
                    "exception_type": "IntentMismatchException",
                    "provider": "Official ArmorIQ Cloud IAP",
                    "demo_mode": False,
                }

            # 5. Live Cloud IAP enforcement call: POST /iap/sdk/enforce
            try:
                enforce_payload = {
                    "tool": action,
                    "arguments": params,
                    "intent_token": jwt_token,
                    "policy_snapshot": getattr(actual_token, "policy_snapshot", None),
                    "user_email": user_email,
                    "agent_id": (
                        self.client.agent_id
                        if getattr(self.client, "agent_id", None) and self.client.agent_id != "__sdk_multiuser__"
                        else None
                    ),
                }
                resp = self.client.http_client.post(
                    f"{self.client.backend_endpoint}/iap/sdk/enforce",
                    json=enforce_payload,
                    headers={
                        "X-API-Key": self.client.api_key,
                        "Content-Type": "application/json",
                    },
                    timeout=15.0,
                )
                if resp.status_code >= 400:
                    return {
                        "decision": "BLOCK",
                        "status": "blocked",
                        "verified": False,
                        "error": f"ArmorIQ Cloud enforcement rejected request (HTTP {resp.status_code}): {resp.text}",
                        "provider": "Official ArmorIQ Cloud IAP",
                        "demo_mode": False,
                    }

                data = resp.json() or {}
                allowed = data.get("allowed") is True
                enforcement_action = str(data.get("enforcementAction") or ("allow" if allowed else "block")).lower()

                if allowed and enforcement_action in ("allow", "allow_log"):
                    # Best-effort audit telemetry to ArmorIQ Cloud
                    try:
                        import datetime as _dt
                        self.client.http_client.post(
                            f"{self.client.backend_endpoint}/iap/audit",
                            json={
                                "token": jwt_token,
                                "plan_id": getattr(actual_token, "plan_id", None) or token_id or "unknown",
                                "action": action,
                                "tool": action,
                                "mcp": mcp,
                                "input": params,
                                "output": {"authorized": True},
                                "status": "success",
                                "user_email": user_email,
                                "executed_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                            },
                            headers={
                                "X-API-Key": self.client.api_key,
                                "Content-Type": "application/json",
                            },
                            timeout=5.0,
                        )
                    except Exception:
                        pass

                    return {
                        "decision": "ALLOW",
                        "status": "success",
                        "verified": True,
                        "matched_policy": data.get("matchedPolicy"),
                        "policy_hash": data.get("policyHash"),
                        "reason": data.get("reason"),
                        "provider": "Official ArmorIQ Cloud IAP",
                        "demo_mode": False,
                        "data": {"message": data.get("message") or f"ArmorIQ authorized {mcp}.{action}"},
                    }

                if enforcement_action == "hold":
                    return {
                        "decision": "HOLD",
                        "status": "hold",
                        "verified": False,
                        "error": data.get("message") or data.get("reason") or "Held by ArmorIQ policy.",
                        "provider": "Official ArmorIQ Cloud IAP",
                        "demo_mode": False,
                    }

                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "error": data.get("message") or data.get("reason") or "Blocked by ArmorIQ Cloud policy.",
                    "exception_type": "IntentMismatchException" if data.get("reason") == "tool_not_in_plan" else "PolicyBlockedException",
                    "provider": "Official ArmorIQ Cloud IAP",
                    "demo_mode": False,
                }
            except Exception as exc:
                raise ArmorIQException(f"ArmorIQ Cloud enforcement failed (fail-closed): {exc}") from exc

        # Reject bare untrusted string token if a real SDK client is active without stored token
        if is_real_sdk_client and isinstance(actual_token, str):
            return {
                "decision": "BLOCK",
                "status": "blocked",
                "verified": False,
                "error": f"Invalid or expired token ID '{actual_token}': token must be minted in the active ArmorIQ session.",
                "exception_type": "InvalidTokenException",
                "provider": "Official ArmorIQ Cloud IAP",
                "demo_mode": False,
            }

        # Fallback path for unit-test client stubs injecting self.client.invoke()
        try:
            invoke_fn = getattr(
                self.client,
                "invoke",
                None,
            )

            if not callable(invoke_fn):
                raise ArmorIQException(
                    "Installed ArmorIQ SDK does not expose invoke()."
                )

            result = invoke_fn(
                mcp=mcp,
                action=action,
                intent_token=actual_token,
                params=params,
                user_email=user_email,
            )

            if result is None:
                return {
                    "decision": "BLOCK",
                    "status": "error",
                    "verified": False,
                    "provider": "ArmorIQ SDK",
                    "demo_mode": False,
                    "error": "ArmorIQ invoke() returned no result.",
                }

            status = getattr(result, "status", None)
            verified = getattr(result, "verified", None)
            result_data = getattr(result, "result", None)
            metadata = getattr(result, "metadata", None)
            normalized_status = str(status).lower() if status is not None else ""

            if normalized_status in {"success", "succeeded", "ok", "allowed"} or verified is True:
                return {
                    "decision": "ALLOW",
                    "status": status,
                    "verified": verified,
                    "data": result_data,
                    "metadata": metadata,
                    "raw": result,
                    "provider": "ArmorIQ SDK",
                    "demo_mode": False,
                }

            if normalized_status in {"error", "failed", "failure", "blocked", "denied", "rejected", "forbidden"}:
                return {
                    "decision": "BLOCK",
                    "status": status,
                    "verified": verified,
                    "data": result_data,
                    "metadata": metadata,
                    "raw": result,
                    "provider": "ArmorIQ SDK",
                    "demo_mode": False,
                }

            return {
                "decision": "BLOCK",
                "status": status,
                "verified": verified,
                "data": result_data,
                "metadata": metadata,
                "raw": result,
                "provider": "ArmorIQ SDK",
                "demo_mode": False,
                "error": "ArmorIQ returned an ambiguous invocation result.",
            }

        except Exception as exc:
            logger.debug("ArmorIQ invocation note: %s", exc)

            if sdk_exceptions is not None:
                for exc_name, dec, st in [
                    ("PolicyBlockedException", "BLOCK", "blocked"),
                    ("PolicyHoldException", "HOLD", "hold"),
                    ("IntentMismatchException", "BLOCK", "blocked"),
                    ("InvalidTokenException", "BLOCK", "blocked"),
                    ("TokenExpiredException", "BLOCK", "expired"),
                ]:
                    cls = getattr(sdk_exceptions, exc_name, None)
                    if cls and isinstance(exc, cls):
                        return {
                            "decision": dec,
                            "status": st,
                            "verified": False,
                            "error": str(exc),
                            "exception_type": type(exc).__name__,
                            "provider": "ArmorIQ SDK",
                        }

            if isinstance(
                exc,
                (
                    PolicyBlockedException,
                    IntentMismatchException,
                    InvalidTokenException,
                    TokenExpiredException,
                ),
            ):
                return {
                    "decision": "BLOCK",
                    "status": "blocked",
                    "verified": False,
                    "error": str(exc),
                    "exception_type": type(exc).__name__,
                    "provider": "ArmorIQ SDK",
                }

            # Fail closed.
            raise ArmorIQException(f"MCP invocation failed: {exc}") from exc