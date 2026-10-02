import os
import json
import pytest

# Enable test harness for pytest test suite
os.environ["ENABLE_TEST_HARNESS"] = "true"


from mock_portal.database import get_db_connection, _ensure_schema
from tests.fixtures.scholarships import TEST_CATALOGUE_SCHOLARSHIPS
from app.scholarship.sources.buddy4study import Buddy4StudySource


@pytest.fixture(autouse=True)
def setup_test_fixtures():
    """
    Seeds test double database rows and injects fixture catalogue for test suites.
    Production code paths never read tests/fixtures.
    """
    # 1. Inject test catalogue into Buddy4Study adapter
    Buddy4StudySource._default_test_catalogue = TEST_CATALOGUE_SCHOLARSHIPS

    # 2. Seed test database
    conn = get_db_connection()
    _ensure_schema(conn)

    conn.execute("DELETE FROM students")
    conn.execute("""
        INSERT INTO students (student_id, name, education, state, annual_income, category, cgpa, documents_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        "student-demo-001",
        "Test Student",
        "Engineering",
        "Punjab",
        450000,
        "General",
        8.5,
        json.dumps(["marksheet_12th.pdf", "income_certificate.pdf", "domicile_proof.pdf", "bonafide_certificate.pdf"])
    ))

    conn.execute("DELETE FROM scholarships")
    for s in TEST_CATALOGUE_SCHOLARSHIPS:
        conn.execute("""
            INSERT OR REPLACE INTO scholarships 
            (scholarship_id, name, scholarship_type, eligible_states_json, eligible_fields_json,
             income_limit, min_cgpa, amount, deadline, required_documents_json,
             source_name, source_url, provider, description, evidence_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            s.scholarship_id,
            s.name,
            s.scholarship_type,
            json.dumps(s.eligible_states),
            json.dumps(s.eligible_fields),
            s.income_limit,
            s.min_cgpa,
            s.amount,
            s.deadline,
            json.dumps(s.required_documents),
            s.source_name,
            s.source_url,
            s.provider,
            s.description,
            json.dumps({})
        ))

    conn.commit()
    conn.close()
