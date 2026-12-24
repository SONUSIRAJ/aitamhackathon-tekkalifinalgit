# Repository Integration & Architecture Plan (Phase 0)

**Date:** 2026-12-16  
**Principle:** Preserve the existing Vanilla JS ES-module SPA + FastAPI + SQLite (MySQL-compatible) + Qdrant + Ollama/Groq stack. Adapt *patterns and validated clinical methods* from the audited repositories without copying unlicensed code (`Navyachhoker/symptom-checker`) or destabilizing FastAPI with heavy R/Java/PyTorch runtimes.

---

## Existing System Audit Summary

| Area | Current Implementation | Gap / Upgrade Needed |
|---|---|---|
| **Auth & Patient Data** | `sqlite_db.py`, `profile_api.py`, `security.py` (PBKDF2, RBAC, audit logs, 20-section profile) | Already strong; keep provenance & add clinical history/intake hooks cleanly. |
| **Medical RAG & AI** | `rag.py` (`aditya_medical_knowledge` + `subrosa_patient_knowledge`), `provider_manager.py` (Groq + Ollama fallback), `voice_api.py` (Whisper + Edge-TTS) | Verified working; add FHIR R4 record ingestion & richer structured citations. |
| **Laboratory Intelligence** | `lab_report_scanner/` + `lab_report_api.py` | Add cross-visit trend comparison, unit normalization helpers, and critical-value flagging. |
| **Symptom Intelligence** | Basic symptom logging in `SymptomsHistoryPage.js` & `api.py` | **Missing:** Adaptive multi-turn clinical interview engine (negation, duration, branching, red-flag priority, no repeated questions). |
| **Early Disease Risk** | Static/demo `EarlyRiskReviewPage.js` | **Missing:** Deterministic validated clinical risk engines (IDRS for Type 2 Diabetes, WHO-aligned CVD/Hypertension screening) with abstention & explainability. |
| **Medical Image AI** | `prescription_scanner/` + `lab_report_scanner/` (document OCR) | Add modality-gated medical image intake & quality/uncertainty metadata (without fake diagnosis). |
| **Recommendations** | Static `FollowUpPage.js` | **Missing:** Evidence-linked personalized recommendation engine tying patient profile, labs, and risk scores together. |

---

## Phased Integration Sequence

1. **Phase 1 – Foundation & Record Interoperability (Module A + B):**
   - Preserve existing SQLite/MySQL-compatible schema and RBAC.
   - Add **FHIR R4 Bundle parser/importer** (inspired by `Synthea` & `Clinical Intelligence Hub`, aligned with ABDM FHIR R4 concepts) so synthetic/real FHIR patient records (conditions, observations, medications, allergies) can be ingested safely with provenance.
2. **Phase 2 – Laboratory Intelligence Upgrade (Module C):**
   - Extend `lab_report_scanner` / `api.py` with standardized test-name mapping (CBC, Glucose, HbA1c, Lipids, LFT, KFT, Thyroid, Electrolytes, Urine), historical trend comparison, and critical-value alerts while preserving lab-supplied reference ranges.
3. **Phase 3 – Adaptive Symptom Intelligence (Module D):**
   - Implement `backend/app/services/symptom_interview.py` (adapting `SymptomAssist` + `NeuroSy-RAG` negation/duration extraction + `symptom-checker` stateful multi-turn branching pattern — written cleanly from scratch in Python under our deterministic-first emergency safety layer).
   - Expose `/api/symptoms/interview/start` and `/api/symptoms/interview/answer` and wire into `SymptomsHistoryPage.js`.
4. **Phase 4 – Early Disease Risk Intelligence (Module E):**
   - Implement `backend/app/services/risk_engine.py` (adapting `OHDSI PLP` & `PyHealth` calibration/abstention/no-leakage discipline) with deterministic **Indian Diabetes Risk Score (IDRS)**, **Hypertension Risk**, and **Cardiovascular Risk** screening engines, explicit missing-field abstention, and plain-language explanations.
   - Wire into `EarlyRiskReviewPage.js` and `/api/risk/assess`.
5. **Phase 5 – Modality-Gated Medical Image Intake (Module F):**
   - Implement `backend/app/services/image_intelligence.py` (adapting `MONAI` bundle/model-card discipline: quality check, format validation, strict modality gating for skin/retinal/chest X-ray, honest unconfigured/unvalidated model disclosure, mandatory clinician review).
6. **Phase 6 – Personalized Health Recommendations (Module H):**
   - Implement `backend/app/services/recommendations.py` generating evidence-linked checkup, lab, and lifestyle recommendations with urgency tier (`routine` / `prompt` / `urgent`), supporting patient data, and clinician review flags.
7. **Phase 7 – Comprehensive Testing & Required Reports:**
   - Add unit + API integration + clinical scenario tests (using Synthea-style FHIR fixtures and `RAG MODEL.txt` categories).
   - Produce `FINAL_TECHNICAL_REPORT.md`, `BUG_FIX_REPORT.md`, `MODEL_EVALUATION_REPORT.md`, `DATA_SOURCE_AND_LICENSE_REPORT.md`, and `DEPLOYMENT_GUIDE.md`.
