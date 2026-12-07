import os
import json
import shutil
import tempfile
import pytest

# Isolate test suite completely from production SQLite DB & uploads directory
_TEST_TMP_DIR = tempfile.mkdtemp(prefix="scholarshield_test_")
os.environ["SCHOLARSHIP_DB_PATH"] = os.path.join(_TEST_TMP_DIR, "test_portal.db")
os.environ["SCHOLARSHIP_UPLOAD_DIR"] = os.path.join(_TEST_TMP_DIR, "uploads")
os.makedirs(os.environ["SCHOLARSHIP_UPLOAD_DIR"], exist_ok=True)

# Enable test harness for pytest test suite and disable search cache by default
os.environ["ENABLE_TEST_HARNESS"] = "true"
os.environ.setdefault("LIVE_SEARCH_CACHE_TTL_SECONDS", "0")


from mock_portal.database import get_db_connection, _ensure_schema
from tests.fixtures.scholarships import TEST_CATALOGUE_SCHOLARSHIPS
from app.scholarship.sources.buddy4study import Buddy4StudySource


@pytest.fixture(scope="session", autouse=True)
def cleanup_test_temp_dir():
    yield
    shutil.rmtree(_TEST_TMP_DIR, ignore_errors=True)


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
