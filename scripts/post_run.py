import json
import os
import urllib.request

port = os.getenv("PORT", "8080")
payload = {
    "student_id": "stu-post-run-check",
    "student_name": "Verification Student",
    "raw_prompt": "Find government engineering scholarships in Punjab I am eligible for and apply.",
    "scholarship_type": "government",
    "target_state": "Punjab",
    "target_field": "Engineering",
    "annual_income": 350000,
    "simulate_out_of_scope_violation": True,
}
data = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(
    f"http://127.0.0.1:{port}/api/agent/run",
    data=data,
    headers={"Content-Type": "application/json"},
)
try:
    with urllib.request.urlopen(req, timeout=60) as resp:
        print(resp.status)
        print(resp.read().decode("utf-8"))
except Exception as e:
    print("ERROR", e)
