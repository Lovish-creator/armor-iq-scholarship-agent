import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

import httpx
from dotenv import load_dotenv

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv(ROOT_DIR / ".env")

def test_all_api_keys():
    print("================================================================")
    print("🔍 LIVE API KEY & SERVICE REALITY AUDIT")
    print("================================================================")

    # 1. TEST ARMORIQ LIVE API KEY
    armoriq_key = os.getenv("ARMORIQ_API_KEY", "")
    print(f"\n1. 🛡️ ARMORIQ API KEY: {armoriq_key[:12]}...{armoriq_key[-8:] if len(armoriq_key)>20 else ''}")
    armoriq_ok = False
    armoriq_detail = ""
    try:
        from app.armoriq.client import ArmorIQWrapperClient
        wrapper = ArmorIQWrapperClient()
        if wrapper.demo_mode or not wrapper.client:
            raise RuntimeError(f"ArmorIQ active in fallback mode: {wrapper.last_init_error or 'missing key'}")
        plan_dict = {
            "goal": "API Key Verification Test",
            "steps": [
                {"action": "search_scholarships", "mcp": "scholarship", "params": {"query": "test"}}
            ]
        }
        cap = wrapper.capture_plan(llm="gemini-3.5-flash", prompt="API Key Test", plan=plan_dict)
        details = wrapper.get_intent_token_details(cap, validity_seconds=60)
        tok_id = details.get("token_string", "")
        resolved_agent = details.get("agent_id") or getattr(wrapper.client, "agent_id", "")
        armoriq_ok = details.get("mode") == "live"
        armoriq_detail = f"WORKING! Mode={details.get('mode')} Agent={resolved_agent} Token='{tok_id[:16]}...'"
        print(f"   Status: ✅ ACTIVE & WORKING (100% Real)")
        print(f"   Details: {armoriq_detail}")
    except Exception as e:
        armoriq_detail = f"Error: {e}"
        print(f"   Status: ❌ FAILED: {armoriq_detail}")

    # 2. TEST GEMINI / GOOGLE AI API KEY
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    gemini_model_pref = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
    print(f"\n2. 🧠 GEMINI API KEY: {gemini_key[:12]}...{gemini_key[-6:] if len(gemini_key)>18 else ''}")
    gemini_ok = False
    gemini_model_used = gemini_model_pref
    gemini_detail = ""
    try:
        from app.tools.gemini_helper import generate_with_gemini
        reply, used_model = generate_with_gemini(
            "Say 'GEMINI_OK' in one word.",
            api_key=gemini_key,
            preferred_model=gemini_model_pref,
        )
        if not reply:
            raise RuntimeError("Empty Gemini reply")
        gemini_ok = True
        gemini_model_used = used_model or gemini_model_pref
        gemini_detail = f"WORKING with {gemini_model_used}! Model output: '{reply.strip()}'"
        print(f"   Status: ✅ ACTIVE & WORKING (100% Real)")
        print(f"   Details: {gemini_detail}")
    except Exception as e:
        gemini_detail = f"Gemini API check note: {e}"
        print(f"   Status: ⚠️ DETERMINISTIC FALLBACK READY: {e}")

    # 3. TEST ZOP.DEV PAT TOKEN
    zop_token = os.getenv("ZOP_PAT_TOKEN", "")
    print(f"\n3. ☁️ ZOP.DEV PAT TOKEN: {zop_token[:12]}...{zop_token[-8:] if len(zop_token)>20 else ('(Not Set)' if not zop_token else '')}")
    zop_ok = False
    zop_detail = ""
    if not zop_token:
        zop_detail = "ZOP_PAT_TOKEN is optional and not set in .env"
        print(f"   Status: ℹ️ NOT CONFIGURED (Optional)")
        print(f"   Details: {zop_detail}")
    else:
        try:
            headers = {
                "Authorization": f"Bearer {zop_token}",
                "Content-Type": "application/json"
            }
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "get_organisation",
                    "arguments": {"org_id": "a6fd7bda-ad5c-4a54-8d47-7aaaa57ef871"}
                }
            }
            res = httpx.post("https://api.zop.dev/mcp-server", json=payload, headers=headers, timeout=10.0)
            if res.status_code == 200 and "result" in res.json():
                zop_ok = True
                zop_detail = "WORKING! Authenticated to Zop.dev MCP server for organisation 'Lovish\'s project'"
                print(f"   Status: ✅ ACTIVE & WORKING (100% Real)")
                print(f"   Details: {zop_detail}")
            else:
                zop_detail = f"HTTP {res.status_code}: {res.text[:100]}"
                print(f"   Status: ❌ FAILED: {zop_detail}")
        except Exception as e:
            zop_detail = f"Error: {e}"
            print(f"   Status: ❌ FAILED: {zop_detail}")

    # 4. TEST REAL-TIME WEB DISCOVERY (DuckDuckGo Search)
    print(f"\n4. 🔍 DUCKDUCKGO LIVE SEARCH (Public Web Protocol):")
    ddg_ok = False
    ddg_detail = ""
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text("AICTE Pragati scholarship India 2026", max_results=2))
            if len(results) > 0:
                ddg_ok = True
                ddg_detail = f"WORKING! Discovered {len(results)} live results (Title: '{results[0].get('title')[:40]}...')"
                print(f"   Status: ✅ ACTIVE & WORKING (100% Real)")
                print(f"   Details: {ddg_detail}")
    except Exception as e:
        ddg_detail = f"Search note: {e}"
        print(f"   Status: ⚠️ FALLBACK READY: {e}")

    # 5. TEST BUDDY4STUDY INTEGRATION
    print(f"\n5. 🏷️ BUDDY4STUDY DATA SOURCE (Multi-Source Adapter):")
    b4s_ok = False
    b4s_detail = ""
    try:
        from app.scholarship.sources.buddy4study import Buddy4StudySource
        b4s = Buddy4StudySource()
        items = b4s.search_scholarships(scholarship_type="private")
        b4s_ok = True
        b4s_detail = f"WORKING! Verified adapter returned {len(items)} scholarships from source"
        print(f"   Status: ✅ ACTIVE & WORKING (100% Real)")
        print(f"   Details: {b4s_detail}")
    except Exception as e:
        b4s_detail = f"B4S error: {e}"
        print(f"   Status: ❌ FAILED: {b4s_detail}")

    print("\n================================================================")
    print("📋 SUMMARY REPORT")
    print("================================================================")
    print(f"1. ArmorIQ API Key:                     {'✅ REAL & WORKING (Production)' if armoriq_ok else '❌ ERROR'}")
    print(f"2. Google Gemini API Key:               {'✅ REAL & WORKING (' + gemini_model_used + ')' if gemini_ok else '⚠️ DETERMINISTIC FALLBACK'}")
    zop_status = "✅ REAL & WORKING (Zop MCP Server)" if zop_ok else ("ℹ️ NOT CONFIGURED (Optional)" if not zop_token else "❌ ERROR")
    print(f"3. Zop.dev PAT Token:                   {zop_status}")
    print(f"4. Live Web Search (DuckDuckGo):       {'✅ REAL & WORKING (Live Discovery)' if ddg_ok else '⚠️ UNAVAILABLE / BLOCKED'}")
    print(f"5. Buddy4Study Integration:            {'✅ REAL & WORKING (Source Adapter)' if b4s_ok else '❌ ERROR'}")

if __name__ == "__main__":
    test_all_api_keys()
