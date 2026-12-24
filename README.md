# Medical AI Project 2.0 — SUB ROSA Integrated Platform

This is the complete integrated project combining:
1. **Main Project (`SUB ROSA v1.0`)** — Existing dashboard, master patient profile, medical records, AI health assistant, clinical review, prescription & lab scanners, nutrition AI, SQLite DB, and Qdrant RAG.
2. **Updated Touchless HR (`Pulse Studio v2`)** — Integrated into `#/rppg-scanner` ("Pulse Scan") with MediaPipe WASM 1.4.0, ORT WebGPU WASM, `face_landmarker.task`, editable React/Vite `studio/` source, `cameraSelect.js`, `signalProcessor.js`, updated DSP/HRV/FFT/ROI modules, and `GET/POST /api/rppg/measurements`.

## Quick Start

```bash
# 1. Copy environment template (never commit real secrets)
cp .env.example .env

# 2. Create an isolated Python 3.10+ virtual environment
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

# 3. Start the integrated FastAPI backend + frontend
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000` in Chrome or Safari.

Demo credentials:
- Patient: `demo.patient@subrosa.example` / `demo123`
- Clinician: `dr.rao@subrosa.example` / `demo123`

## Running Automated Tests

```bash
# Pulse Studio v2 DSP & wrapper tests
node --test tests/test_rppg_heartbeat.mjs tests/test_signal_processor.mjs

# Main project backend API tests
python3 tests/test_backend_api.py
```

## Notes
- Raw training datasets (`data/external/` images, `B_Disease_Grading.zip`), duplicate nested `Medical-hackathon-/`, `backend.zip`, broken `.venv`, and real `.env` files were excluded from this deliverable. See `INTEGRATION_REPORT.md` and `DEPENDENCY_REPORT.md` for details.
