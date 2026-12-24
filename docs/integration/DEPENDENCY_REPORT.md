# DEPENDENCY_REPORT.md

## Python Dependencies (`backend/requirements.txt`)
Core runtime packages (verified under Python 3.12.9):
- `fastapi>=0.110.0` (tested with `0.140.13`)
- `uvicorn>=0.29.0` (tested with `0.52.0`)
- `pydantic>=2.6.0` (tested with `2.13.4`)
- `pydantic-settings>=2.2.0` (tested with `2.16.3`)
- `python-dotenv>=1.0.0`
- `pillow>=10.0.0` (tested with `12.3.0`)
- `pillow-heif>=0.16.0` (**added**, tested with `1.9.0` in isolated venv — required to decode `.heic` Eye Scanner pilot images)
- `reportlab>=4.0.0`, `python-multipart>=0.0.9`, `httpx>=0.27.0`, `websockets>=12.0`, `pypdf>=4.0.0`, `qdrant-client>=1.9.0`

Eye Scanner ML/CV packages (installed in test environment):
- `torch` (`2.16.0`), `torchvision` (`0.29.2`)
- `opencv-python-headless` (`5.1.0.95`)
- `numpy` (`2.3.5`), `scipy` (`1.18.0`), `scikit-learn` (`1.10.0`), `pandas` (`3.1.2`), `matplotlib` (`3.11.2`)
- `google-genai` (`3.12.0`) — optional, only needed for consented Gemini qualitative eye observations (`GEMINI_API_KEY`).

## Frontend / Browser Dependencies
- Node.js 18+ (tested with `v24.20.0`) for running JS unit tests or rebuilding `src/rppg/heartbeat/studio/`.
- Bundled assets (no CDN required):
  - MediaPipe WASM 1.4.0 (`src/rppg/heartbeat/pulse-studio/wasm-1.4.0/`)
  - ONNX Runtime WebGPU WASM (`src/rppg/heartbeat/pulse-studio/ort/`)
  - Face Landmarker model (`src/rppg/heartbeat/pulse-studio/models/face_landmarker.task`)
- Browser requirements: Modern Chrome/Edge/Safari with `navigator.mediaDevices.getUserMedia` camera permission for live rPPG scanning and Eye Scanner camera capture.

## Environment Variables (`.env.example`)
See `.env.example` for all required/optional keys (`APP_ENV`, `ALLOWED_ORIGINS`, `SESSION_SECRET`, `OLLAMA_*`, `GROQ_*`, `GEMINI_*`).
