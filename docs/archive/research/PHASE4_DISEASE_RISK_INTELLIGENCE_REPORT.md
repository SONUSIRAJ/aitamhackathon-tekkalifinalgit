# Phase 4: Early Disease Risk Intelligence Report

**Date:** 2026-12-16

## Implementation Status
- **Implemented and tested:**
  - `risk_engine.py`: Unified patient-specific risk engine (`gather_patient_risk_inputs`) reading from `patient_profiles`, `lifestyle_records` (`tobacco_use`, `physical_activity`), `family_histories`, `conditions` (`clinical_status`), `vital_measurements` (`device_source`), and `lab_results` (`Total Cholesterol`), with >90-day stale-measurement warnings.
  - **IDRS (`IDRS-Mohan-2005-v1`):** All 4 Mohan et al. 2005 categories (Age, Sex-specific Waist, 4-tier Physical Activity `0/10/20/30`, Family History), missing-input abstention, and source citations.
  - **Hypertension Screening (`BP-Screen-Rule-v1`):** Repeat-reading count, implausible reading guard (`systolic <= diastolic`), hypertensive crisis escalation (`>=180/120`), non-diagnostic framing.
  - **Cardiovascular Screening (`CVD-Heuristic-Factor-Screen-v1`):** Laboratory-aware vs non-laboratory variants, `18–79` adult eligibility gate, missing-input abstention, no unsupported probabilities.
  - **Risk History (`risk_assessments` SQLite table):** Immutable assessment snapshots (`save_risk_assessments`, `list_risk_assessments`), `POST /api/clinical/risk/assess`, `GET /api/clinical/risk/history`.
  - **Frontend Dashboard (`EarlyRiskReviewPage.js`):** Interactive screening trigger, waist input, risk history viewer, and transparent screening-only badges.
- **Implemented but not clinically validated:** All three deterministic screening rules require formal clinician review and prospective cohort validation.
- **Not implemented:** Calibrated ML risk models (PyHealth / OHDSI PLP) — deferred until credentialed, population-representative clinical datasets are available.
