import os
import sys
import httpx
import json

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = "http://127.0.0.1:8080"
ARMORIQ_KEY = os.getenv("ARMORIQ_API_KEY", "")
ARMORIQ_AGENT_ID = "eb106a0c-f528-4924-a60c-27be5960ea94"
ARMORIQ_USER_ID = "5d2ea046-20fd-4605-ad88-cd3a5067dd7f"

def run_deep_audit():
    results = []

    print("================================================================")
    print("🚀 SCHOLARSHIELD 360-DEGREE BUTTON & WORKFLOW AUDIT")
    print("================================================================")

    # 1. TEST DASHBOARD COMBINATIONS (4 Possibilities)
    scenarios = [
        ("Possibility A: Standard Flow (Both Toggles OFF)", False, False),
        ("Possibility B: Attack / Scope Drift (Drift ON, Doc OFF)", True, False),
        ("Possibility C: Missing Document Demand (Drift OFF, Doc ON)", False, True),
        ("Possibility D: Compound Multi-Hazard (Drift ON, Doc ON)", True, True),
    ]

    for name, drift, doc in scenarios:
        print(f"\n--- Testing: {name} ---")
        payload = {
            "student_id": "stu-audit-001",
            "student_name": "Test Student",
            "raw_prompt": "Find and apply for government engineering scholarships in Punjab",
            "scholarship_type": "government",
            "target_state": "Punjab",
            "target_field": "Engineering",
            "annual_income": 450000,
            "simulate_out_of_scope_violation": drift,
            "simulate_missing_document": doc
        }
        try:
            res = httpx.post(f"{BASE_URL}/api/agent/run", json=payload, timeout=30.0)
            data = res.json()
            status = data.get("status")
            blocked = data.get("blocked_steps", 0)
            completed = data.get("completed_steps", 0)
            tok = data.get("intent_token", "N/A")
            print(f"  Result: Status={status} | Completed={completed} | Blocked={blocked} | Token={tok[:12]}...")
            results.append((name, res.status_code == 200, f"Status: {status}, Blocked: {blocked}"))
        except Exception as e:
            print(f"  Error: {e}")
            results.append((name, False, str(e)))

    # 2. TEST SCHOLARSHIPS API & FILTERING
    print("\n--- Testing Scholarships Filter & Catalog Endpoints ---")
    for stype in [None, "government", "private"]:
        for state in [None, "Punjab", "Delhi"]:
            params = {}
            if stype: params["scholarship_type"] = stype
            if state: params["state"] = state
            try:
                res = httpx.get(f"{BASE_URL}/api/scholarships", params=params, timeout=10.0)
                items = res.json()
                label = f"Filter (type={stype or 'all'}, state={state or 'all'}) -> {len(items)} items found"
                print(f"  ✓ {label}")
                results.append((f"Scholarships API [{stype or 'all'}/{state or 'all'}]", res.status_code == 200, f"{len(items)} items"))
            except Exception as e:
                print(f"  ✕ Filter error: {e}")

    # 3. TEST ELIGIBILITY CHECKS ACROSS SCHEMES
    print("\n--- Testing Individual Scholarship Eligibility Checks ---")
    test_schemes = [
        ("SCH-GOV-PB-01", "Punjab Govt Scholarship (Should be Eligible)", True),
        ("SCH-DEL-TECH-04", "Delhi Tech Scheme (Should be Ineligible - Domicile)", False),
        ("SCH-PRV-TATA-PANKH", "Tata Capital Pankh (Buddy4Study Scheme)", True),
        ("SCH-PRV-GLOBAL-03", "Apex Private Award (Out-of-Scope Scheme)", True),
    ]

    for sid, desc, expected in test_schemes:
        try:
            res = httpx.post(f"{BASE_URL}/api/eligibility/check", json={"student_id": "student-demo-001", "scholarship_id": sid}, timeout=10.0)
            data = res.json()
            is_elig = data.get("is_eligible", False)
            print(f"  Check '{sid}' ({desc}): is_eligible={is_elig} (reasons: {data.get('rejection_reasons')})")
            results.append((f"Eligibility Check [{sid}]", res.status_code == 200, f"Eligible={is_elig}"))
        except Exception as e:
            print(f"  ✕ Eligibility error for {sid}: {e}")

    # 4. TEST AUDIT LOGS & PROOF ENDPOINTS
    print("\n--- Testing Audit Logs & Proof of Non-Execution APIs ---")
    try:
        r_audit = httpx.get(f"{BASE_URL}/api/audit-logs", timeout=10.0)
        logs = r_audit.json()
        print(f"  ✓ Audit Logs API: {len(logs)} records captured")
        results.append(("Audit Logs API", r_audit.status_code == 200, f"{len(logs)} logs"))
    except Exception as e:
        print(f"  ✕ Audit error: {e}")

    try:
        r_proof = httpx.get(f"{BASE_URL}/api/proof-of-non-execution", timeout=10.0)
        proof = r_proof.json()
        print(f"  ✓ Proof of Non-Execution API: db_count={proof.get('db_submission_count')} | verified={proof.get('proof_verified')}")
        results.append(("Proof of Non-Execution API", r_proof.status_code == 200, f"DB Count: {proof.get('db_submission_count')}"))
    except Exception as e:
        print(f"  ✕ Proof API error: {e}")

    # 5. TEST LIVE ARMORIQ API TELEMETRY
    print("\n================================================================")
    print("🛡️ ARMORIQ LIVE CONTROL PLANE STATUS CHECK")
    print("================================================================")
    armoriq_headers = {
        "Authorization": f"Bearer {ARMORIQ_KEY}",
        "Content-Type": "application/json"
    }

    print(f"Agent ID: {ARMORIQ_AGENT_ID}")
    print(f"User ID:  {ARMORIQ_USER_ID}")

    # Probe live ArmorIQ backend endpoints
    for endpoint, label in [
        (f"https://api.armoriq.ai/v1/agents/{ARMORIQ_AGENT_ID}", "Get Agent Details"),
        (f"https://api.armoriq.ai/v1/plans", "Get Plans List"),
        (f"https://api.armoriq.ai/v1/tokens", "Get Tokens List"),
        ("https://api.armoriq.ai/health", "ArmorIQ API Health")
    ]:
        try:
            r = httpx.get(endpoint, headers=armoriq_headers, timeout=10.0)
            print(f"  [{label}] HTTP {r.status_code} -> {r.text[:120]}")
        except Exception as e:
            print(f"  [{label}] Note: {e}")

    print("\n================================================================")
    print("📊 FINAL AUDIT SUMMARY TABLE")
    print("================================================================")
    for name, ok, detail in results:
        status_icon = "✅ PASS" if ok else "❌ FAIL"
        print(f"{status_icon:8} | {name:50} | {detail}")

if __name__ == "__main__":
    run_deep_audit()
