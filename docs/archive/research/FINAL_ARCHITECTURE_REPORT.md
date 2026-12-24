# Final Architecture Report

**Date:** 2026-12-16

- **Frontend:** Vanilla JavaScript ES-module SPA (`index.html`, `src/main.js`, `src/pages/*`, `src/components/*`, `src/services/apiClient.js`, `src/services/store.js`).
- **Backend:** Python 3.12 + FastAPI (`backend/app/main.py`) with 6 modular routers: `api.py`, `profile_api.py`, `voice_api.py`, `prescription_scanner_api.py`, `lab_report_api.py`, `clinical_intelligence_api.py`.
- **Database:** SQLite (`backend/runtime_data/subrosa.db`) as authoritative patient-record store (20+ normalized tables including `risk_assessments`, `medical_image_assessments`, `symptom_interview_sessions`, `health_recommendations`, `medical_knowledge_sources`).
- **Vector Store:** Qdrant local on-disk (`backend/runtime_data/qdrant_local`) with shared singleton client (`subrosa_patient_knowledge` + `aditya_medical_knowledge`).
- **AI & Voice:** Groq (`openai/gpt-oss-20b`, `whisper-large-v3-turbo`) + local Ollama fallback (`qwen3.5:latest`, `qwen3:4b`, `nomic-embed-text:latest`) + `edge-tts` (`en-IN`, `hi-IN`, `te-IN`).
- **Specialized Pipelines:** PaddleOCR + RapidFuzz (Prescription & Lab scanners), Pulse Studio rPPG (Touchless HR).
