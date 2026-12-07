import os
import httpx


def run_tests():
    base_url = os.getenv("PORTAL_BASE_URL", "http://127.0.0.1:8080")
    student_id = "stu-btn-001"
    httpx.post(
        f"{base_url}/api/student/register",
        json={
            "student_id": student_id,
            "name": "Button Check Student",
            "state": "Punjab",
            "education": "B.Tech Computer Science",
            "annual_income": 250000,
            "category": "General",
        },
        timeout=15.0,
    )

    print("==================================================")
    print("TEST 1: NORMAL EXECUTION (Both Toggles OFF)")
    print("==================================================")
    payload_normal = {
        "student_id": student_id,
        "student_name": "Button Check Student",
        "raw_prompt": "Find and apply for government engineering scholarships in Punjab",
        "scholarship_type": "government",
        "target_state": "Punjab",
        "target_field": "Engineering",
        "annual_income": 250000,
        "simulate_out_of_scope_violation": False,
        "simulate_missing_document": False
    }
    res1 = httpx.post(f"{base_url}/api/agent/run", json=payload_normal, timeout=90.0)
    data1 = res1.json()
    print("Workflow Status:", data1.get("status"))
    print("Completed Steps:", data1.get("completed_steps"), "/ Total:", data1.get("total_steps"))
    print("Blocked Steps:", data1.get("blocked_steps"))
    print("Token ID:", data1.get("intent_token"))
    for s in data1.get("step_results", []):
        print(f"  Step {s['step_id']}: {s['action']:22} -> Decision: {s['armoriq_decision']:6} | Status: {s['status']}")

    print("\n==================================================")
    print("TEST 2: ATTACK / SCOPE DRIFT RUN (Requires ENABLE_TEST_HARNESS=true)")
    print("==================================================")
    payload_drift = {**payload_normal, "simulate_out_of_scope_violation": True}
    res2 = httpx.post(f"{base_url}/api/agent/run", json=payload_drift, timeout=90.0)
    data2 = res2.json()
    print("Workflow Status:", data2.get("status"))
    print("Completed Steps:", data2.get("completed_steps"), "/ Total:", data2.get("total_steps"))
    print("Blocked Steps:", data2.get("blocked_steps"))
    for s in data2.get("step_results", []):
        print(f"  Step {s['step_id']}: {s['action']:22} -> Decision: {s['armoriq_decision']:6} | Status: {s['status']}")

    print("\n==================================================")
    print("TEST 3: MISSING DOCUMENT RUN (Requires ENABLE_TEST_HARNESS=true)")
    print("==================================================")
    payload_doc = {**payload_normal, "simulate_missing_document": True}
    res3 = httpx.post(f"{base_url}/api/agent/run", json=payload_doc, timeout=90.0)
    data3 = res3.json()
    print("Workflow Status:", data3.get("status"))
    for s in data3.get("step_results", []):
        print(f"  Step {s['step_id']}: {s['action']:22} -> Decision: {s['armoriq_decision']:6} | Status: {s['status']}")

if __name__ == "__main__":
    run_tests()
