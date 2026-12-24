# Final Technical Report

**Date:** 2026-12-16  
**Project:** SUB ROSA ADITYA — Personal Health Intelligence & Clinical Decision Support Platform

## 1. Architecture Summary
- **Frontend:** Vanilla JavaScript ES-module SPA (`index.html`, `src/main.js`, `src/pages/*`, `src/components/*`). React was **not** introduced, preserving the existing architecture.
- **Backend:** Python 3.12 + FastAPI (`backend/app/main.py`) with modular routers (`api.py`, `profile_api.py`, `voice_api.py`, `prescription_scanner_api.py`, `lab_report_api.py`, `clinical_intelligence_api.py`).
- **Databases:** SQLite (`backend/runtime_data/subrosa.db`, schema aligned with `database/schema.sql`) for patient records and audit logs; local on-disk Qdrant (`backend/runtime_data/qdrant_local`) for `subrosa_patient_knowledge` and `aditya_medical_knowledge`.
- **AI & Voice:** Groq (`openai/gpt-oss-20b` + `whisper-large-v3-turbo`) with automatic fallback to local Ollama (`qwen3.5:latest` / `qwen3:4b`) and `nomic-embed-text:latest` embeddings; `edge-tts` (`en-IN`, `hi-IN`, `te-IN`) + Groq TTS for voice output.

## 2. Implemented Intelligence Modules
- **Module A & B (Patient & Record Intelligence):** 20-section patient profile + `fhir_importer.py` (Synthea/ABDM FHIR R4 Bundle parser) + PaddleOCR/RapidFuzz Prescription Scanner + Lab Report Scanner.
- **Module D (Adaptive Symptom Intelligence):** `symptom_interview.py` — deterministic-first emergency pre-check, domain classification, negation/duration/severity extraction, single-question conditional branching (`EN`/`HI`/`TE`).
- **Module E (Early Disease Risk Intelligence):** `risk_engine.py` — deterministic Indian Diabetes Risk Score (IDRS), Hypertension screening, and Cardiovascular screening with explicit missing-data abstention.
- **Module F (Medical Image Intelligence):** `image_intelligence.py` — format/resolution checks, strict modality gating (`skin_photo`, `retinal_photo`, `chest_xray`), honest unconfigured-weights disclosure, mandatory clinician review.
- **Module G (Approved Medical Knowledge RAG):** `rag.py` + `medical_knowledge_sources` table + upload/approve/reject endpoints + `approved_only=True` Qdrant retrieval + citations.
- **Module H (Personalized Recommendations):** `recommendations.py` — evidence-linked checkup/follow-up recommendations with urgency tier (`routine` / `prompt` / `urgent`) and clinician-review flags.

## 3. Verified Test Results
- `node --test tests/test_frontend_modules.mjs tests/test_rppg_heartbeat.mjs` → **8/8 passed**.
- `unittest tests/test_clinical_intelligence.py tests/test_backend_api.py tests/test_v1_chat_assistant.py tests/test_phase2_personality_engine.py` → **17/17 passed**.
- Live server verification (`http://127.0.0.1:8123`): Groq EN/HI/TE chat (`0.50s–1.50s`), Groq Whisper (`200 OK`), Edge-TTS (`200 OK`), Approved RAG citation filtering, and Prescription Scanner (`0.998` confidence) all passed.
