# Deployment & Startup Guide

**Date:** 2026-12-16

## 1. Prerequisites
- **Python:** 3.12+
- **Node.js:** 18+ (for running frontend tests)
- **Ollama:** Running on `http://localhost:11434` with:
  ```bash
  ollama pull qwen3.5:latest
  ollama pull nomic-embed-text:latest
  ```

## 2. Python Dependencies
```bash
pip install -r backend/requirements.txt
pip install opencv-python-headless rapidfuzz paddleocr paddlepaddle edge-tts
```

## 3. Environment Configuration (`.env`)
```env
CHAT_ONLY_MODE=false
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen3.5:latest
OLLAMA_EMBED_MODEL=nomic-embed-text:latest

CLOUD_AI_ENABLED=true
GROQ_ENABLED=true
GROQ_MODEL=openai/gpt-oss-20b
GROQ_API_KEY=<your_groq_api_key>
```

## 4. Start Backend & Frontend
The FastAPI server serves both the `/api/*` endpoints and the static Vanilla JS SPA (`index.html` + `src/`):
```bash
python3 -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8123
```
Open `http://127.0.0.1:8123` in your browser.

## 5. Run Automated Tests
*(Stop the running `uvicorn` server first so Qdrant's local `.lock` file is free during `unittest`.)*
```bash
node --test tests/test_frontend_modules.mjs tests/test_rppg_heartbeat.mjs
python3 -m unittest tests/test_clinical_intelligence.py tests/test_backend_api.py tests/test_v1_chat_assistant.py tests/test_phase2_personality_engine.py
```
