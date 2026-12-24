# End-to-End Test Report

**Date:** 2026-12-16

| Scenario | Coverage | Result |
|---|---|---|
| **A. Patient Onboarding & Isolation** | Registration, profile, allergies, meds, vitals, restart persistence, cross-patient `403` | **Verified working** (`test_backend_api.py`, `test_clinical_intelligence.py`, live restart test) |
| **B. Laboratory Workflow** | Upload, OCR/text extraction, unit validation, trend analysis, critical flags | **Verified working** (`test_lab_report_engine.py`, `test_phase2_lab_intelligence_trends_and_critical`) |
| **C. Symptom Investigation** | Adaptive branching, combo red flags, SQLite resume, `401`/`403` auth | **Verified working** (`test_clinical_intelligence.py`) |
| **D. Disease-Risk Assessment** | IDRS (`0–100`), BP crisis & implausible guard, CVD `18–79` gate, abstention, history | **Verified working** (`test_clinical_intelligence.py`) |
| **E. Medical Image Intake** | Format/res/corruption checks, modality gating, `not_configured` status, history | **Verified working** (`test_clinical_intelligence.py`) |
| **F. Personalized Recommendations** | Context aggregation, allergy safety, emergency priority, status `PATCH`, `403` clinician guard | **Verified working** (`test_phase6_personalized_recommendations_and_cross_patient_isolation`) |
| **G. RAG + Groq + Ollama + Voice** | Approved-source citation, EN/HI/TE chat (`0.50s–1.50s`), Whisper STT, Edge-TTS | **Verified working** (live `127.0.0.1:8123` checks + `test_phase1/2/3`) |
