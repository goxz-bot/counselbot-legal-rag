# CounselBot Local Verification Runbook

Quick steps to verify the SQL RAG ethical wall and JWT auth service locally before opening a pull request.

## 1. Run Linter
```bash
ruff check backend tests
```

## 2. Run Fast Unit Tests
```bash
python -m pytest -q tests/test_sql_rag.py tests/test_auth.py
```

## 3. Expected Checks
- All 10 SQLite authorizer & ethical-wall tests in `tests/test_sql_rag.py` pass.
- All 3 JWT & seed-user tests in `tests/test_auth.py` pass.
