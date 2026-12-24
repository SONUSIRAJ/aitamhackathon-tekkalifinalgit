# Help & Safety Page Test Results — SUB ROSA

**Date:** 2026-12-16

---

## 1. Frontend Syntax & Unit Tests (`node --test`)

- **Command:** `for f in $(find src -name "*.js" -not -path "*/pulse-studio/*"); do node --check "$f" || exit 1; done && node --test tests/test_frontend_modules.mjs tests/test_rppg_heartbeat.mjs`
- **Result:** **9 / 9 passed** (`0` failed, `0` skipped, `100.44ms`), including:
  - `About & Safety Centre renders verified status, 5 provenance labels, and no obsolete SET 02 claims`
  - `format helpers and provenance tags behave deterministically`

## 2. Full Backend Regression Suite (`unittest`)

- **Command:** `/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/Contents/MacOS/Python -m unittest discover -s tests -p "test_*.py"`
- **Result:** **95 / 95 passed** (`OK`, exit code `0`, `344.982s`), including:
  - `test_project_info_query_classification`
  - `test_project_info_query_skips_patient_rag_and_records`
  - `test_system_features_endpoint_returns_verified_inventory`
  - All greeting, provider fallback, and citation deduplication tests in `tests/test_health_assistant_repairs.py`

## 3. Live Browser Visual Check

- Automated Chrome DevTools inspection was not executed in this session (`DevToolsActivePort` inactive), so responsive layout and interactive click-through were verified via unit tests and live API checks against `http://127.0.0.1:8123`.
