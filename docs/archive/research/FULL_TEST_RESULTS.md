# Full Test Results Report (Phase 2)

**Date:** 2026-12-16

## 1. Frontend Tests (`node --test`)
- **Command:** `node --test tests/test_frontend_modules.mjs tests/test_rppg_heartbeat.mjs`
- **Result:** **8 passed, 0 failed, 0 skipped** (`59.8 ms`).
- **Scope:** XSS escaping, Master Patient Profile schema (20 sections / 8 tabs), provenance formatting, rPPG filters, 5-algorithm consensus (POS/CHROM/JADE ICA/PCA/Green), HRV, ROI glare/shadow rejection, RppgEngine.

## 2. Backend Python Test Suite (`unittest discover`)
- **Command:** `python3 -m unittest discover -s tests -p "test_*.py"`
- **Result:** **74 passed, 0 failed, 0 skipped, 0 errors** (`79.421 s`).
- **Included Suites:**
  - `test_backend_api.py` — Auth, session revocation, RBAC, memories, conversations, RAG search, rPPG log (**Verified working**).
  - `test_clinical_intelligence.py` — FHIR R4 parser/dedup/version check, adaptive symptom interview + combo red flags + auth check, IDRS/HTN/CVD + abstention + pediatric gate, image modality gating + low-res rejection, emergency recommendations (**Verified working**).
  - `test_lab_report_engine.py` — Lab report extraction, normalization, RBAC, history (**Verified working**).
  - `test_phase1_ai_provider.py` — Localhost guard, disabled cloud policy (isolated in test), mocked error/cancellation/streaming, live Ollama `qwen3.5:latest` health & chat (**Mixed: mocked error paths + live Ollama**).
  - `test_phase2_personality_engine.py` — 14-module assembly order, prompt-injection defense, admin config (**Verified working**).
  - `test_phase3_multilingual.py` — EN/HI/TE/Romanized/Mixed detection, emergency + negation, Groq provider mocked & live checks (**Mixed: mocked + live**).
  - `test_prescription_scanner.py` — OCR/extractor/drug-matcher/confidence/API workflow (**Mixed: unit + API integration**).
  - `test_v1_chat_assistant.py` — 125-scenario v1 chat matrix (**Mocked LLM**, `chat_only_mode=True` isolated).

## 3. External Service Dependencies Observed
- **Ollama (`127.0.0.1:11434`):** Live & verified (`qwen3.5:latest`, `qwen3:4b`, `nomic-embed-text:latest`).
- **Groq API (`api.groq.com`):** Live & verified (`openai/gpt-oss-20b`, `whisper-large-v3-turbo`).
- **Edge-TTS (`speech.platform.bing.com`):** Live & verified (`en-IN`, `hi-IN`, `te-IN`).
