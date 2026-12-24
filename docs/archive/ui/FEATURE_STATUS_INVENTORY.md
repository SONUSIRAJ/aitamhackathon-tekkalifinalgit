# Feature Status Inventory — SUB ROSA

**Date:** 2026-12-16  
**Source of Truth:** `backend/app/services/feature_status.py`, `src/data/featureStatus.js`, `GET /api/system/features`

| Capability | Verified Status | Evidence in Codebase |
|---|---|---|
| Patient health records | Operational and tested | `backend/app/db/sqlite_db.py`, `backend/app/routers/profile_api.py`, `PatientProfilePage.js`, `HealthRecordsPage.js`, `MedicalDocumentsPage.js` |
| Prescription OCR | Partially operational | `backend/app/services/prescription_scanner/`, `PrescriptionScannerPage.js` (PaddleOCR + selective TrOCR work; optional `opencv`/`rapidfuzz` packages enhance quality/matching when installed) |
| Laboratory OCR | Operational and tested | `backend/app/services/lab_report_scanner/`, `LabReportsPage.js` |
| Medical RAG and Qdrant | Operational and tested | `backend/app/services/rag.py` (`qdrant_local` + `nomic-embed-text:latest` + approved-source filtering + citation deduplication) |
| Patient database | Operational and tested | `backend/app/db/sqlite_db.py` (`subrosa.db` SQLite with patient-level authorization and audit logging) |
| Supabase integration and RLS | Not configured | No Supabase client or RLS policies exist in the codebase; FastAPI session and patient access controls enforce isolation |
| Disease-risk screening | Operational and tested | `backend/app/services/risk_engine.py` (IDRS, blood-pressure screening, `CVD-Heuristic-Factor-Screen-v1` — screening only, not a diagnosis) |
| Symptom investigation | Operational and tested | `backend/app/services/symptom_interview.py` (adaptive interview, persistent sessions, deterministic red-flag checks, EN/HI/TE) |
| Medical image inference | Not configured | `backend/app/services/image_intelligence.py` (upload/validation works; specialist diagnostic model weights are not configured) |
| Personalized recommendations | Operational and tested | `backend/app/services/recommendations.py` (checkup, specialty, lifestyle recommendations & follow-up tracking) |
| Contactless rPPG | Experimental | `src/rppg/heartbeat/TouchlessScannerPage.js` + `pulse-studio/` (requires validation against clinical equipment) |
| Discharge SMS | Planned | `backend/app/contracts/automation.py` (`StubAutomationDispatcher` only; no live SMS gateway connected) |
| Voice interaction | Operational and tested | Groq Whisper STT + Edge-TTS / browser playback in `AiAssistantPage.js` |
