# FILE_CHANGE_MANIFEST.md

## Added Files & Directories
- `src/rppg/` — Replaced with complete Pulse Studio v2 (`cameraSelect.js`, `signalProcessor.js`, updated `TouchlessScannerPage.js`, `rppgEngine.js`, `algorithms.js`, `filters.js`, `fft.js`, `hrv.js`, `jade.js`, `roiExtractor.js`, `pulse-studio/` with `wasm-1.4.0/`, `ort/`, `models/face_landmarker.task`, and editable `studio/` React/Vite source).
- `src/pages/EyeScannerPage.js` — Same-origin iframe wrapper page for Eye Scanner with auth session sync.
- `backend/app/routers/eye_scanner_api.py` — Authenticated FastAPI router adapter delegating directly to `eye_scanner/src/app.py`.
- `eye_scanner/` — Complete Eye Scanner runtime (`src/`, `web_app/`, `samples/pilot_initial/`, `data/models/`, `data/app_history/`, `data/app_artifacts/`, `data/processed/`, `data/pilot_initial/`, `research/`, `tests/`, plus 5 metadata JSON/CSV files for `/api/research/overview` & `/api/datasets/registry`).
- `tests/test_signal_processor.mjs` — Added from Pulse Studio v2 (adapted to integrated `src/` paths).
- `README.md`, `INTEGRATION_REPORT.md`, `FILE_CHANGE_MANIFEST.md`, `DEPENDENCY_REPORT.md`, `TESTING_REPORT.md`, `KNOWN_ISSUES.md`.

## Modified Files
- `backend/app/main.py` — Registered `eye_scanner_router` and mounted `/eye-scanner` static files (`eye_scanner/web_app`).
- `backend/app/routers/api.py` — Added `GET /api/rppg/measurements` (preserving all existing endpoints).
- `backend/requirements.txt` — Added `pillow-heif>=0.16.0` for `.heic` image decoding.
- `src/components/Sidebar.js` — Added independent `Eye Scanner` nav item (`#/eye-scanner`) inside `Health Tools`.
- `src/main.js` — Registered `#/eye-scanner` route and wired `isPulseStudioMounted` / `updateTouchlessScannerHistory` for `#/rppg-scanner`.
- `src/utils/dom.js` — Added `eye` SVG icon.
- `src/services/apiClient.js` — Added `fetchRppgMeasurements(patientId)`.
- `eye_scanner/web_app/index.html` — Changed `/static/styles.css` and `/static/app.js` to relative `./styles.css` and `./app.js`.
- `eye_scanner/web_app/app.js` — Added `getAuthHeaders()`, `authFetch()`, XHR auth headers, and Blob-based protected image loading.
- `.env.example` — Unified template containing placeholder keys for Main Project + Eye Scanner (no real credentials).
- `tests/test_rppg_heartbeat.mjs` — Updated to Pulse Studio v2 tests with corrected `../src/` import paths.

## Excluded (Per Decision 1 & Security)
- Real `.env` files containing `GROQ_API_KEY` and `GEMINI_API_KEY`.
- `eye /data/external/` raw training image datasets (~3.33 GB).
- `eye /B_Disease_Grading.zip` (202.6 MB).
- Duplicate nested `Medical-hackathon-/` directory, `backend.zip`, and broken `.venv/`.
