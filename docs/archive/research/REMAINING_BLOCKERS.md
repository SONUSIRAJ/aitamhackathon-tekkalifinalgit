# Remaining Blockers & Next-Phase Requirements

**Date:** 2026-12-16

## 1. Technical / Engineering Blockers
- **MySQL Migration (Not Implemented):** Runtime uses SQLite (`backend/runtime_data/subrosa.db`). Moving to MySQL requires installing a MySQL driver, converting SQLite-specific DDL/queries, and running an approved data migration.
- **Frontend Integration for `/api/clinical/*` (Not Implemented):** The backend endpoints (`/api/clinical/fhir/parse`, `/symptoms/start`, `/symptoms/answer`, `/risk/assess`, `/images/inspect`, `/recommendations`) are verified via API tests, but `SymptomsHistoryPage.js` and `EarlyRiskReviewPage.js` are not yet wired to them.
- **In-Memory Symptom Sessions (Implemented in Memory Only):** `symptom_interview.py` stores sessions in `self._sessions`; persistence in SQLite is needed for multi-worker or restart-safe sessions.

## 2. Hardware, Model & Dataset Blockers
- **Medical Imaging Models (Not Configured / Blocked by Hardware & Licensing):** `image_intelligence.py` has no loaded clinical vision weights (`model_status: "not_configured"`). Enabling MONAI Model Zoo bundles (e.g. Chest X-Ray, Dermatology, Retinal) requires PyTorch + MONAI installation, GPU/VRAM sizing verification, and per-bundle license/intended-use review.
- **Credentialed Clinical Datasets (Blocked by Missing Access):** MIMIC-IV and eICU require PhysioNet credentialing and Data Use Agreements.

## 3. Human Clinical-Review Requirements
- **Requires Clinical Validation:** IDRS, Hypertension screening, CVD factor screening, adaptive symptom question trees, combination red-flag rules, and personalized recommendation templates must be reviewed by qualified clinicians and evaluated on real, representative Indian outpatient cohorts before any clinical use.
