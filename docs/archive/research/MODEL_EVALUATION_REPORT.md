# Model Evaluation & Clinical Limitations Report

**Date:** 2026-12-16

## 1. Inference Models Active
- **Cloud Chat (Primary when `GROQ_API_KEY` set):** `openai/gpt-oss-20b` via Groq (`0.50s–1.50s` observed latency across EN/HI/TE).
- **Local Chat (Fallback / Offline):** `qwen3.5:latest` via Ollama (`3.8s–6.8s` with `think=False`).
- **Embeddings:** `nomic-embed-text:latest` via Ollama (unit-normalized vectors in Qdrant `aditya_medical_knowledge`).
- **Speech-to-Text:** `whisper-large-v3-turbo` via Groq (`200 OK`).
- **Text-to-Speech:** `edge-tts` (`en-IN-NeerjaNeural`, `hi-IN-SwaraNeural`, `te-IN-ShrutiNeural`) + Groq `canopylabs/orpheus-v1-english` (EN).
- **Prescription OCR:** `PaddleOCR` (`PP-OCRv6_medium_det` + `PP-OCRv6_medium_rec`) + `RapidFuzz` (`0.99` OCR confidence, `0.998` overall confidence on synthetic 3-medicine test).

## 2. Deterministic Risk Engines (`risk_engine.py`)
- **IDRS (Type 2 Diabetes Screening):** Deterministic scoring (`0–100`) verified by unit tests (`score=90`, `High` tier on high-risk fixture; `abstained=True` when any required input is missing).
- **Hypertension & CVD Screening:** Deterministic threshold/factor scoring with explicit abstention on incomplete inputs.
- **Clinical Validation Gap:** No real-world prospective cohort (AUROC/AUPRC/calibration curve on Indian outpatient EHRs) has been run in this prototype. Screening outputs are explicitly marked `is_diagnosis: false`.

## 3. Medical Imaging (`image_intelligence.py`)
- Modality-gated (`skin_photo`, `retinal_photo`, `chest_xray`), minimum `224x224` resolution check.
- **Clinical Vision Weights:** Not configured locally (`model_status: "not_configured"`). No synthetic or unvalidated disease scores are fabricated.
