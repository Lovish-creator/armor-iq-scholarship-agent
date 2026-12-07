import os
import time
import threading
import logging
from typing import Optional, Tuple, List, Dict

logger = logging.getLogger("gemini_helper")

DEFAULT_MODEL_CANDIDATES: List[str] = [
    "gemini-3-flash-preview",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
]

_COOLDOWN_LOCK = threading.Lock()
_UNAVAILABLE_UNTIL: Dict[str, float] = {}


def get_gemini_model_candidates(preferred_model: Optional[str] = None) -> List[str]:
    """
    Returns ordered list of verified Gemini models to attempt, starting with
    the configured GEMINI_MODEL env var and falling back across healthy models
    on transient 503/429/404 responses (skipping recently quota-exhausted models).
    """
    primary = (preferred_model or os.getenv("GEMINI_MODEL") or "gemini-3-flash-preview").strip()
    now = time.monotonic()
    ordered: List[str] = []
    with _COOLDOWN_LOCK:
        for m in [primary] + DEFAULT_MODEL_CANDIDATES:
            if m and m not in ordered and _UNAVAILABLE_UNTIL.get(m, 0.0) <= now:
                ordered.append(m)
        if not ordered:
            for m in [primary] + DEFAULT_MODEL_CANDIDATES:
                if m and m not in ordered:
                    ordered.append(m)
    return ordered


def generate_with_gemini(
    prompt: str,
    response_mime_type: Optional[str] = None,
    preferred_model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Calls Google GenAI SDK with automatic fallback across healthy Gemini models.
    Returns (response_text, model_used) or (None, None) if unavailable/failed.
    """
    gemini_key = (api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not gemini_key:
        return None, None

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        logger.warning("google-genai package unavailable: %s", exc)
        return None, None

    try:
        http_opts = types.HttpOptions(
            timeout=10000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        client = genai.Client(api_key=gemini_key, http_options=http_opts)
    except Exception:
        client = genai.Client(api_key=gemini_key)
    config = {"response_mime_type": response_mime_type} if response_mime_type else None

    for model_name in get_gemini_model_candidates(preferred_model):
        try:
            kwargs = {"model": model_name, "contents": prompt}
            if config is not None:
                kwargs["config"] = config
            resp = client.models.generate_content(**kwargs)
            if resp and getattr(resp, "text", None):
                return resp.text, model_name
        except Exception as exc:
            err_low = str(exc).lower()
            if "429" in err_low or "resource_exhausted" in err_low or "404" in err_low or "not_found" in err_low:
                with _COOLDOWN_LOCK:
                    _UNAVAILABLE_UNTIL[model_name] = time.monotonic() + 300.0
            elif "503" in err_low or "unavailable" in err_low:
                with _COOLDOWN_LOCK:
                    _UNAVAILABLE_UNTIL[model_name] = time.monotonic() + 45.0
            logger.warning("Gemini model '%s' unavailable/failed: %s", model_name, exc)
            continue

    return None, None
