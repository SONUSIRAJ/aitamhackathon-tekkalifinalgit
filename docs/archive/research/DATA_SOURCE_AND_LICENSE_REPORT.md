# Data Source, Standards & License Report

**Date:** 2026-12-16

## 1. Audited Open-Source Repositories
| Repository | License | Usage Decision |
|---|---|---|
| `K-Tanish/symptom-assist` | `Apache-2.0` | Architectural reference for FastAPI symptom extraction & visit summaries. |
| `shivesh900/neurosy-rag` | `MIT` | Reference for negation/duration extraction & abstention (synthetic data NOT treated as clinical proof). |
| `Navyachhoker/symptom-checker` | `NONE` (Unlicensed) | **No code copied.** Conceptual reference only for multi-turn branching. |
| `arturo-natella/clinical-intelligence-hub` | `BSD-2-Clause` | Reference for provenance-linked timeline & FHIR concepts. |
| `sunlabuiuc/PyHealth` | `MIT` | Reference for clinical prediction & calibration metrics (kept out of FastAPI runtime). |
| `Project-MONAI/MONAI` & `model-zoo` | `Apache-2.0` (per-bundle weight licenses vary) | Reference for modality gating & model-card discipline. |
| `synthetichealth/synthea` | `Apache-2.0` | Reference for synthetic FHIR R4 Bundle test fixtures. |
| `OHDSI/PatientLevelPrediction` | `Apache-2.0` (DESCRIPTION) | R-based research reference for cohort/calibration methodology. |

## 2. Medical Data Standards & APIs
- **ABDM FHIR R4 / HL7 FHIR R4:** `fhir_importer.py` parses `Patient`, `Condition`, `Observation`, `MedicationRequest`/`MedicationStatement`, and `AllergyIntolerance` resources with provenance tracking (`fhir_imported`).
- **Clinical Guidelines & RAG Sources:** Stored in `medical_knowledge_sources` with `approval_status` (`pending` | `approved` | `rejected`), `author_org`, `publication_date`, `last_reviewed_date`, `jurisdiction`, and `expiry_date`. Only `approved` sources are retrieved by Qdrant during chat.
- **Restricted Datasets (MIMIC-IV, eICU):** Not included and not accessed; any future use requires PhysioNet credentialing and DUA compliance.
