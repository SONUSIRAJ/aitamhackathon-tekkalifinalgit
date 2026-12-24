# GitHub Repository Audit (Phase 0)

**Audit Date:** 2026-12-16  
**Target Project:** SUB ROSA ADITYA (Vanilla JS ES-module SPA + FastAPI + SQLite/MySQL-compatible schema + Qdrant + Ollama/Groq)

---

## 1. SymptomAssist AI (`K-Tanish/symptom-assist`)
1. **Repository URL:** https://github.com/K-Tanish/symptom-assist
2. **Current Commit & Last Update:** `bed8e0f360` (`2026-08-02T17:40:54Z`)
3. **License:** `Apache-2.0` (`License.md`)
4. **Programming Languages:** Python, JavaScript/HTML/CSS
5. **Frameworks:** FastAPI (`app/`), Docker
6. **Architecture:** Modular FastAPI backend (`app/`) with multi-modal symptom input (text/audio/image), RAG + knowledge graph context, and structured clinician visit summary generation (`SYSTEM_ARCHITECTURE.md`).
7. **AI Models:** LLM APIs (Groq/Gemini) + vector retrieval.
8. **Training Datasets:** Curated symptom-condition knowledge data (`data/`).
9. **Required API Keys:** Cloud LLM API key (e.g., Groq/Gemini) in `.env.example`.
10. **Installation Requirements:** Python + FastAPI + Docker (`Dockerfile`).
11. **Existing Automated Tests:** Basic CI/tests under `.github` / `app/`.
12. **Security Limitations:** Standard prototype auth; requires backend RBAC and patient-level isolation when adapted.
13. **Clinical Limitations:** Not clinically validated; condition scoring is educational/heuristic only.
14. **Genuinely Implemented:** FastAPI endpoints, symptom extraction, red-flag checks, visit summary generation.
15. **Only Planned/Demonstrated:** Clinical validation and production EHR integration.
16. **What We Can Reuse:** Pattern for layered FastAPI symptom extraction, red-flag pre-check, explainable condition scoring, and clinician visit summary export.
17. **What We Should Rebuild:** Symptom knowledge graph & deterministic scoring tailored to our SQLite/MySQL patient history and `RAG MODEL.txt` safety rules.
18. **Compatibility:** High (Python/FastAPI + Groq).

---

## 2. NeuroSy-RAG (`shivesh900/neurosy-rag`)
1. **Repository URL:** https://github.com/shivesh900/neurosy-rag
2. **Current Commit & Last Update:** `e17952014d` (`2026-10-09T16:52:20Z`)
3. **License:** `MIT` (`LICENSE`)
4. **Programming Languages:** Python, HTML/JS (`web/`)
5. **Frameworks:** Python web app (`app.py`), scikit-learn (`models/`, `neurosy/`)
6. **Architecture:** Neuro-symbolic pipeline combining NLP symptom extraction, negation/duration parsing, Random Forest / Decision Tree classifiers, knowledge graph validation, rule-based reasoning, and retrieval-grounded explanations.
7. **AI Models:** Random Forest, Decision Tree (`scikit-learn`), RAG embeddings/LLM.
8. **Training Datasets:** Synthetic symptom-disease training datasets (`data/`, `scripts/`). **Must NOT be represented as clinically validated.**
9. **Required API Keys:** Optional LLM key depending on RAG backend.
10. **Installation Requirements:** `requirements.txt`, `requirements-optional.txt`.
11. **Existing Automated Tests:** `tests/` directory present.
12. **Security Limitations:** Prototype web app (`app.py`) without multi-role clinical RBAC or DPDP/HIPAA audit logging.
13. **Clinical Limitations:** Trained on synthetic data; confidence calibration and abstention are demonstrated on synthetic benchmarks only.
14. **Genuinely Implemented:** NLP symptom/negation/duration extraction, tree-based classifier, KG validation, unit tests.
15. **Only Planned/Demonstrated:** Real-world clinical validation.
16. **What We Can Reuse:** Design patterns for negation-aware symptom extraction, duration parsing, confidence calibration, and abstention thresholds.
17. **What We Should Rebuild:** Deterministic clinical rule + calibrated risk scoring integrated with our existing `multilingual_safety.py` and `sqlite_db.py`.
18. **Compatibility:** High (Python).

---

## 3. AI Medical Triage Agent (`Navyachhoker/symptom-checker`)
1. **Repository URL:** https://github.com/Navyachhoker/symptom-checker
2. **Current Commit & Last Update:** `469c816d45` (`2026-10-24T15:57:45Z`)
3. **License:** `NONE` (No license file in repository — **do not copy code**; use as architectural reference only).
4. **Programming Languages:** Python, JavaScript
5. **Frameworks:** LangGraph, FastAPI (`backend/`), PostgreSQL, Docker Compose
6. **Architecture:** Stateful multi-turn LangGraph agent (`backend/`) with conditional routing for adaptive follow-up questions, urgency classification, and Groq LLM inference.
7. **AI Models:** Groq LLMs.
8. **Training Datasets:** None (prompt/workflow-driven).
9. **Required API Keys:** `GROQ_API_KEY`.
10. **Installation Requirements:** `docker-compose.yml`, LangGraph, PostgreSQL.
11. **Existing Automated Tests:** Minimal/none at root.
12. **Security Limitations:** Unlicensed; prototype session handling; relies on LLM for triage routing which risks hallucination or missed emergencies if not guarded deterministically.
13. **Clinical Limitations:** Unvalidated LLM-driven urgency scoring.
14. **Genuinely Implemented:** Multi-turn stateful FastAPI + LangGraph workflow and Groq integration.
15. **Only Planned/Demonstrated:** Clinical safety validation and production auth.
16. **What We Can Reuse:** Architectural pattern for stateful multi-turn symptom interview (one question at a time, no repeated questions, conditional branching).
17. **What We Should Rebuild:** Build our own deterministic-first adaptive interview state machine in Python (no unlicensed code copied, and deterministic emergency rules run *before* LLM).
18. **Compatibility:** Conceptual only (no code copying due to missing license).

---

## 4. Clinical Intelligence Hub (`arturo-natella/clinical-intelligence-hub`)
1. **Repository URL:** https://github.com/arturo-natella/clinical-intelligence-hub
2. **Current Commit & Last Update:** `0989f1c229` (`2026-11-11T06:11:14Z`)
3. **License:** `BSD-2-Clause` (`LICENSE`)
4. **Programming Languages:** Python
5. **Frameworks:** Custom Python pipeline + macOS launchd monitors (`*.plist`)
6. **Architecture:** Local-first clinical record ingestion, anatomy/ontology mapping (`download_anatomy.py`, `download_mapping.py`), FHIR/PDF/DICOM handling, timeline & cross-specialty analysis.
7. **AI Models:** Configurable LLM/vision helpers.
8. **Training Datasets:** Ontology/anatomy mappings downloaded via scripts.
9. **Required API Keys:** Optional cloud APIs depending on config.
10. **Installation Requirements:** Python + local scripts.
11. **Existing Automated Tests:** Limited; relies on Playwright/API monitors.
12. **Security Limitations:** Desktop-oriented scripts; lacks web RBAC.
13. **Clinical Limitations:** Prototype cross-specialty synthesis; not a certified diagnostic system.
14. **Genuinely Implemented:** Mapping downloaders, documentation (`docs/`), local ingestion concepts.
15. **Only Planned/Demonstrated:** Full DICOM clinical viewer & enterprise FHIR server.
16. **What We Can Reuse:** Provenance-linked medical timeline, lab trend comparison, and drug-interaction check patterns.
17. **What We Should Rebuild:** Native integration into our existing `lab_report_scanner` and `profile_api.py`.
18. **Compatibility:** Moderate (Python concepts compatible; macOS plists not needed).

---

## 5. PyHealth (`sunlabuiuc/PyHealth`)
1. **Repository URL:** https://github.com/sunlabuiuc/PyHealth
2. **Current Commit & Last Update:** `beb1c3a221` (`2026-12-16T14:19:52Z`)
3. **License:** `MIT` (`LICENSE`)
4. **Programming Languages:** Python (`>=3.12,<3.14` in PyHealth 2.x)
5. **Frameworks:** PyTorch, scikit-learn, pandas (`pyproject.toml`)
6. **Architecture:** Modular EHR ML toolkit (`pyhealth/`): `Dataset` -> `Task` -> `Model` -> `Trainer` -> `Metrics` (AUROC, AUPRC, calibration).
7. **AI Models:** RETAIN, Dipole, Transformer, AdaCare, StageNet, XGBoost, Logistic Regression.
8. **Training Datasets:** Loaders for MIMIC-III, MIMIC-IV, eICU, OMOP, SleepEDF (require credentialed PhysioNet access).
9. **Required API Keys:** None (PhysioNet credentials required for MIMIC/eICU data).
10. **Installation Requirements:** Heavy ML stack (`torch`, `scikit-learn`, etc.); recommended in a **separate ML environment** so it does not destabilize our FastAPI backend.
11. **Existing Automated Tests:** Comprehensive pytest suite + CI (`.github`).
12. **Security Limitations:** Research toolkit, not a clinical web server.
13. **Clinical Limitations:** Models trained on US ICU datasets (MIMIC/eICU) do **not** generalize directly to Indian outpatient populations without external validation and recalibration.
14. **Genuinely Implemented:** Full EHR dataset loaders, 20+ clinical ML models, evaluation & calibration metrics.
15. **Only Planned/Demonstrated:** Out-of-the-box Indian outpatient deployment.
16. **What We Can Reuse:** Evaluation metrics (sensitivity, specificity, AUROC, AUPRC, Brier/calibration) and cohort feature-engineering structure.
17. **What We Should Rebuild:** Lightweight calibrated clinical risk engines (IDRS, WHO South Asia CVD, Hypertension) directly in our backend without pulling heavy PyTorch into FastAPI.
18. **Compatibility:** Separate ML service/env only.

---

## 6. MONAI & MONAI Model Zoo (`Project-MONAI/MONAI`, `Project-MONAI/model-zoo`)
1. **Repository URLs:** https://github.com/Project-MONAI/MONAI & https://github.com/Project-MONAI/model-zoo
2. **Current Commits & Last Updates:** `MONAI`: `b4dce70e16` (`2026-12-10T22:04:16Z`); `model-zoo`: `40b7bfbb26` (`2026-12-02T23:34:12Z`)
3. **License:** `Apache-2.0` (repository code; **individual bundle weights have per-bundle licenses** in `docs/data_license.txt`).
4. **Programming Languages:** Python
5. **Frameworks:** PyTorch, MONAI, MONAI Bundle
6. **Architecture:** Medical imaging preprocessing, transforms, 2D/3D segmentation/classification/detection, reproducible MONAI Bundles (`models/`).
7. **AI Models:** SwinUNETR, VISTA-3D, MAISI, DenseNet/ResNet medical classifiers (per-modality bundles).
8. **Training Datasets:** Modality-specific public datasets (e.g., Medical Segmentation Decathlon, BraTS, ChestX-ray14 — check each bundle's model card).
9. **Required API Keys:** None (HuggingFace optional for some weights).
10. **Installation Requirements:** PyTorch + `monai` + GPU/MPS recommended for 3D volumes.
11. **Existing Automated Tests:** Extensive unit/integration tests (`runtests.sh`, `.github`).
12. **Security Limitations:** Research framework; not an FDA/CDSCO-cleared diagnostic device.
13. **Clinical Limitations:** Each bundle is validated **only** for its specific modality, anatomy, and resolution; never apply a model across unrelated body parts.
14. **Genuinely Implemented:** Production-grade transforms, bundle CLI, inference pipelines.
15. **Only Planned/Demonstrated:** Out-of-the-box multi-modality clinical clearance.
16. **What We Can Reuse:** Image quality/format validation, modality gating, and bundle-style model-card metadata tracking.
17. **What We Should Rebuild:** Modality-gated, human-review-required medical image intake & uncertainty reporting in our backend.
18. **Compatibility:** Separate GPU/ML worker recommended if heavy PyTorch bundles are added later.

---

## 7. Synthea (`synthetichealth/synthea`)
1. **Repository URL:** https://github.com/synthetichealth/synthea
2. **Current Commit & Last Update:** `0857400eac` (`2026-11-25T14:29:16Z`)
3. **License:** `Apache-2.0` (`LICENSE`, `NOTICE`)
4. **Programming Languages:** Java (Gradle)
5. **Frameworks:** Java state-transition Generic Module Framework (GMF)
6. **Architecture:** Synthetic patient population generator outputting HL7 FHIR R4, C-CDA, and CSV records (`run_synthea`, `config/`).
7. **AI Models:** Deterministic/probabilistic clinical state machines (non-LLM).
8. **Training Datasets:** Epidemiological statistics (US census/CDC-derived defaults).
9. **Required API Keys:** None.
10. **Installation Requirements:** JDK 11+ & Gradle.
11. **Existing Automated Tests:** Gradle test suite.
12. **Security Limitations:** Generates synthetic data only (safe for testing, zero real PHI).
13. **Clinical Limitations:** Synthetic US-calibrated populations; **never** present Synthea outputs as real-world clinical validation.
14. **Genuinely Implemented:** Full FHIR R4 / CSV synthetic patient generation (demographics, conditions, meds, allergies, labs, encounters).
15. **Only Planned/Demonstrated:** Native Indian epidemiological calibration (requires custom modules).
16. **What We Can Reuse:** Synthetic FHIR R4 / patient test fixtures for integration testing our ingestion, lab trend, and risk pipelines.
17. **What We Should Rebuild:** Python FHIR R4 Bundle parser/importer in our backend (compatible with Synthea & ABDM FHIR R4).
18. **Compatibility:** High as an external test-data generator.

---

## 8. OHDSI PatientLevelPrediction (`OHDSI/PatientLevelPrediction`)
1. **Repository URL:** https://github.com/OHDSI/PatientLevelPrediction
2. **Current Commit & Last Update:** `65beb0d042` (`2026-12-12T14:35:15Z`)
3. **License:** `NONE` / Apache-2.0 declared in `DESCRIPTION` (R package metadata; verify before any code reuse).
4. **Programming Languages:** R (with C++ and `reticulate` Python hooks)
5. **Frameworks:** OHDSI HADES (`SqlRender`, `DatabaseConnector`, `FeatureExtraction`, `Cyclops`)
6. **Architecture:** Standardized cohort construction -> covariate extraction -> model training -> internal & external validation on OMOP CDM.
7. **AI Models:** Regularized logistic regression (`Cyclops`), gradient boosting, deep learning (`DeepPatientLevelPrediction`).
8. **Training Datasets:** Any OMOP CDM v5+ database.
9. **Required API Keys:** None.
10. **Installation Requirements:** R + Java + HADES packages.
11. **Existing Automated Tests:** R `testthat` suite.
12. **Security Limitations:** Research analytics package, not a web API.
13. **Clinical Limitations:** Requires real longitudinal OMOP cohorts for valid risk models.
14. **Genuinely Implemented:** Full cohort/prediction/calibration/validation methodology.
15. **Only Planned/Demonstrated:** Direct Python FastAPI embedding (R-based).
16. **What We Can Reuse:** Methodology only: strict cohort/index-date separation (no data leakage), probability calibration, sensitivity/specificity/AUROC/AUPRC reporting.
17. **What We Should Rebuild:** Python-native risk evaluation & calibration module in our backend.
18. **Compatibility:** Research reference only (R-based; do not force R into our Python stack).
