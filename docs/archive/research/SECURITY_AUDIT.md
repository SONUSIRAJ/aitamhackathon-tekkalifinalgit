# Security Audit Report (Phase 2)

**Date:** 2026-12-16

## 1. Verified Controls
- **Authentication & Sessions (`security.py`):** HMAC-SHA256 signed session tokens backed by `authentication_sessions` table with 24h expiry and server-side revocation (`revoked=1`). Passwords hashed with PBKDF2-HMAC-SHA256 (120,000 iterations + per-user random salt).
- **Authorization & Patient Isolation:** `check_patient_access` enforces role-based access (`patient` own ID only, `clinician` active assignment, `caregiver` active scoped authorization, `admin` denied raw clinical reads).
  - **Defect Found & Fixed:** `/api/clinical/symptoms/answer` previously lacked `check_patient_access` on the session's `patient_id`. Fixed by adding `get_session_patient_id()` and enforcing `check_patient_access` before `submit_answer`.
- **Upload & Input Validation:**
  - `/api/clinical/images/inspect` now enforces `MAX_IMAGE_BYTES = 10 MB` (`413 Payload Too Large` on excess) and validates image readability & resolution via `PIL`.
  - `/api/clinical/fhir/parse` rejects non-`Bundle` inputs, non-4.x `fhirVersion`, and non-list `entry`.
  - SQLite queries use parameterized `?` placeholders throughout.
- **Rate Limiting & Audit Logging:** `enforce_rate_limit` active on clinical endpoints; `log_audit` records actions without logging raw PHI or API keys.
- **Secrets Management:** `GROQ_API_KEY` stored in `.env` only, never logged or returned in API responses.

## 2. Remaining Security Considerations
- **CORS:** `ALLOWED_ORIGINS` defaults to `http://localhost:8123,http://127.0.0.1:8123` (appropriate for local dev; must be restricted to production domain on deploy).
- **HTTPS / Encryption at Rest:** Local dev server runs over HTTP `127.0.0.1`; production deployment requires TLS termination and encrypted disk/DB storage.
- **Symptom Session Persistence:** `symptom_interview_service` uses an in-memory dict (`_sessions`); migrating to SQLite with user-scoped ownership is recommended for multi-worker production.
