# Deployment Readiness Report

**Date:** 2026-12-16

## Staging Readiness: **READY**
- Local FastAPI + Vanilla JS SPA runs on `http://127.0.0.1:8123` with Ollama (`127.0.0.1:11434`), SQLite (`subrosa.db`), Qdrant (`qdrant_local`), PaddleOCR, Edge-TTS, and optional Groq (`GROQ_API_KEY` in `.env`).
- All 79 backend tests and 8 frontend tests pass.

## Public Production Readiness: **NOT READY (Blockers Listed Below)**
1. **TLS & Hosting:** Local dev runs over HTTP `127.0.0.1`; requires HTTPS reverse proxy, restricted `ALLOWED_ORIGINS`, and non-empty `SESSION_SECRET`.
2. **Database:** SQLite is appropriate for single-node staging/demo; multi-worker production requires PostgreSQL or MySQL migration + automated encrypted backups.
3. **Clinical & Legal Sign-Off:** Requires qualified clinician validation of all risk/symptom/lab/recommendation rules and DPDP/ABDM legal review.
4. **Medical Imaging Models:** Specialist MONAI/clinical vision weights are `not_configured` and require GPU/validated weights before enabling automated image findings.
