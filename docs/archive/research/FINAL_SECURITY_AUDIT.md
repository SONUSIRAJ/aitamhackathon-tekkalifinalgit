# Final Security Audit Report

**Date:** 2026-12-16

- **Authentication & Sessions:** PBKDF2-HMAC-SHA256 password hashing (120k iterations + random salt); HMAC-SHA256 tokens backed by `authentication_sessions` with 24h expiry and server-side revocation.
- **Patient Isolation Verified via API Tests:** Cross-patient access attempts (`403 Forbidden`) verified across `/api/profile/full`, `/api/clinical/risk/history`, `/api/clinical/images/history`, `/api/clinical/recommendations`, and `/api/clinical/symptoms/answer`; unauthenticated requests rejected (`401`).
- **Upload & Input Protection:** 10 MB cap (`413`) + `PIL.Image.verify()` + EXIF stripping on medical images; 20 MB cap on lab reports; parameterized SQLite queries; rate limiting via `enforce_rate_limit`.
- **Secret Management:** `GROQ_API_KEY` stored in `.env` (excluded by `.gitignore`), never logged or returned in API responses.
- **Privacy & DPDP / ABDM Notes:** Local dev runs over HTTP `127.0.0.1` without disk-level SQLite encryption; TLS termination, encrypted storage, formal DPDP legal review, and explicit cloud-consent enforcement are required before public production.
