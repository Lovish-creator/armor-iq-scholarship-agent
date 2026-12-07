import os
import sys
import httpx

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = os.getenv("PORTAL_BASE_URL", "http://127.0.0.1:8080")


def run_deep_audit():
    results = []

    print("================================================================")
    print("🚀 SCHOLARSHIELD 360-DEGREE LIVE AUDIT (NO SYNTHETIC SEEDS)")
    print("================================================================")

    # Ensure audit student exists cleanly
    audit_student = "stu-audit-001"
    httpx.post(
        f"{BASE_URL}/api/student/register",
        json={
            "student_id": audit_student,
            "name": "Audit Verification Student",
            "state": "Punjab",
            "education": "B.Tech Computer Science",
            "annual_income": 250000,
            "category": "General",
            "cgpa": 8.2,
        },
        timeout=15.0,
    )

    # 1. Trigger live search so catalog contains real live discoveries
    print("\n--- Triggering Live Search Discovery ---")
    try:
        r_search = httpx.get(
            f"{BASE_URL}/api/scholarships/search",
            params={"type": "all", "q": "NSP AICTE scholarship India"},
            timeout=45.0,
        )
        search_data = r_search.json()
        print(f"  ✓ Live search returned {search_data.get('count', 0)} real scholarship(s)")
        results.append(("Live Scholarship Search", r_search.status_code == 200, f"{search_data.get('count', 0)} discovered"))
    except Exception as e:
        print(f"  ✕ Live search error: {e}")
        results.append(("Live Scholarship Search", False, str(e)))

    # 2. Test Dashboard Agent Runs
    scenarios = [
        ("Standard Discovery Run", False, False),
        ("Scope Drift Guardrail Test", True, False),
        ("Missing Document Demand Test", False, True),
    ]

    for name, drift, doc in scenarios:
        print(f"\n--- Testing: {name} ---")
        payload = {
            "student_id": audit_student,
            "student_name": "Audit Verification Student",
            "raw_prompt": "Find government engineering scholarships in India I am eligible for and apply.",
            "scholarship_type": "government",
            "target_state": "Punjab",
            "target_field": "Engineering",
            "annual_income": 250000,
            "simulate_out_of_scope_violation": drift,
            "simulate_missing_document": doc,
        }
        try:
            res = httpx.post(f"{BASE_URL}/api/agent/run", json=payload, timeout=60.0)
            data = res.json()
            status = data.get("status")
            blocked = data.get("blocked_steps", 0)
            completed = data.get("completed_steps", 0)
            tok = data.get("intent_token") or "N/A"
            print(f"  Result: Status={status} | Completed={completed} | Blocked={blocked} | Token={str(tok)[:16]}...")
            results.append((name, res.status_code == 200, f"Status: {status}, Blocked: {blocked}"))
        except Exception as e:
            print(f"  Error: {e}")
            results.append((name, False, str(e)))

    # 3. Test Scholarships Catalog & Eligibility Check on Discovered Items
    print("\n--- Testing Scholarships Catalog & Eligibility Checks ---")
    try:
        res_cat = httpx.get(f"{BASE_URL}/api/scholarships", timeout=10.0)
        items = res_cat.json()
        results.append(("Scholarships Catalog API", res_cat.status_code == 200, f"{len(items)} items"))
        for item in items[:3]:
            sid = item["scholarship_id"]
            r_el = httpx.post(
                f"{BASE_URL}/api/eligibility/check",
                json={"student_id": audit_student, "scholarship_id": sid},
                timeout=10.0,
            )
            el_data = r_el.json()
            print(f"  Check '{sid}': verdict={el_data.get('verdict')} eligible={el_data.get('is_eligible')}")
            results.append((f"Eligibility [{sid}]", r_el.status_code == 200, f"verdict={el_data.get('verdict')}"))
    except Exception as e:
        print(f"  ✕ Catalog/Eligibility error: {e}")

    # 4. Test Audit Logs & Proof Endpoints (Aligned Keys)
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
        print(
            f"  ✓ Proof of Non-Execution API: submitted={proof.get('total_portal_submitted_applications')} "
            f"| executed={proof.get('executed_tool_submissions')} | proof_valid={proof.get('proof_valid')}"
        )
        results.append(("Proof of Non-Execution API", r_proof.status_code == 200 and bool(proof.get("proof_valid")), str(proof)))
    except Exception as e:
        print(f"  ✕ Proof API error: {e}")

    print("\n================================================================")
    print("📊 FINAL AUDIT SUMMARY TABLE")
    print("================================================================")
    for name, ok, detail in results:
        status_icon = "✅ PASS" if ok else "❌ FAIL"
        print(f"{status_icon:8} | {name:42} | {detail}")


if __name__ == "__main__":
    run_deep_audit()
