import os
import sqlite3
import json
from typing import List, Dict, Any, Optional

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scholarship_portal.db")
DB_PATH = os.getenv("SCHOLARSHIP_DB_PATH", DEFAULT_DB_PATH)

_initialized_paths = set()


def _resolve_db_path() -> str:
    return os.getenv("SCHOLARSHIP_DB_PATH", DEFAULT_DB_PATH)


def get_db_connection():
    db_path = _resolve_db_path()
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    if db_path not in _initialized_paths:
        _ensure_schema(conn)
        _initialized_paths.add(db_path)
    return conn


def _ensure_schema(conn):
    """
    Create all tables if they don't already exist.
    Columns for scholarship criteria are nullable to reflect real source data.
    """
    cursor = conn.cursor()

    # Students table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            student_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            education TEXT,
            state TEXT,
            annual_income INTEGER,
            category TEXT,
            cgpa REAL,
            documents_json TEXT NOT NULL DEFAULT '[]'
        )
    """)

    # Scholarships table with nullable criteria and source provenance
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS scholarships (
            scholarship_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            scholarship_type TEXT,
            eligible_states_json TEXT,
            eligible_fields_json TEXT,
            income_limit INTEGER,
            min_cgpa REAL,
            amount INTEGER,
            deadline TEXT,
            required_documents_json TEXT,
            source_name TEXT,
            source_url TEXT,
            provider TEXT,
            description TEXT,
            fetched_at TEXT,
            evidence_json TEXT,
            apply_url TEXT,
            criteria_flags_json TEXT
        )
    """)

    # Uploaded Vault Documents table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_documents (
            doc_id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            doc_type TEXT,
            original_filename TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            extracted_text_snippet TEXT,
            uploaded_at TEXT NOT NULL
        )
    """)

    # Short-TTL Live Search Cache table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS search_cache (
            cache_key TEXT PRIMARY KEY,
            results_json TEXT NOT NULL,
            cached_at TEXT NOT NULL
        )
    """)

    # Applications table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            application_id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            scholarship_id TEXT NOT NULL,
            status TEXT NOT NULL,
            intent_token TEXT,
            applied_at TEXT,
            rejection_reason TEXT
        )
    """)

    # Tool Execution & ArmorIQ Audit Table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tool_execution_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            action TEXT NOT NULL,
            tool TEXT NOT NULL,
            target_scholarship_id TEXT,
            intent_token TEXT,
            armoriq_decision TEXT NOT NULL,
            executed INTEGER NOT NULL,
            detail TEXT
        )
    """)

    # Safely migrate existing tables if columns are missing
    for col in [
        ("evidence_json", "TEXT"),
        ("fetched_at", "TEXT"),
        ("source_name", "TEXT"),
        ("source_url", "TEXT"),
        ("provider", "TEXT"),
        ("description", "TEXT"),
        ("apply_url", "TEXT"),
        ("criteria_flags_json", "TEXT"),
    ]:
        try:
            cursor.execute(f"ALTER TABLE scholarships ADD COLUMN {col[0]} {col[1]}")
        except Exception:
            pass

    for col in [
        ("email", "TEXT"),
    ]:
        try:
            cursor.execute(f"ALTER TABLE students ADD COLUMN {col[0]} {col[1]}")
        except Exception:
            pass

    conn.commit()


def init_db():
    """
    Initializes database schema.
    Zero synthetic or hardcoded demo data is seeded into production database.
    """
    conn = get_db_connection()
    _ensure_schema(conn)
    conn.close()
