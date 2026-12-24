# TESTING_REPORT.md

## Executed Automated & Integration Tests

| Test Suite | Command / Method | Result |
|---|---|---|
| Pulse Studio v2 DSP & Wrapper Tests | `node --test tests/test_rppg_heartbeat.mjs tests/test_signal_processor.mjs` | **PASS** (14/14 passed, 0 failed) |
| JavaScript Syntax Verification | `node --check` on `Sidebar.js`, `main.js`, `EyeScannerPage.js`, `dom.js`, `apiClient.js`, `eye_scanner/web_app/app.js` | **PASS** |
| Main Project Backend API Tests | `python tests/test_backend_api.py` (isolated venv) | **PASS** (5/5 passed in 1.103s) |
| Eye Scanner Auth Enforcement (`APP_ENV=production`) | All 8 GET endpoints without token → `401`; with Bearer token → `200` | **PASS** |
| Protected Artifact Streaming | `GET /api/artifacts/{id}/original` without token → `401`; with token → `200 image/png` | **PASS** |
| Pulse Studio v2 Backend API | `GET /api/rppg/measurements` (authenticated) → `200`, 2 records | **PASS** |
| Eye Scanner Trained `.pt` Model Availability | `/api/retinal/status`: DR grading, lesion seg, and FIVES vessel models all `True` | **PASS** |
| Retinal DR PyTorch Model Inference | `POST /api/retinal/predict` (512×512 PNG, auth) → `200`, `idrid-dr-efficientnet-b0-v1.0` | **PASS** |
| All 7 Pilot `.heic` Images (`pillow-heif 1.9.0`) | `POST /api/analyze/pilot` (auth): `IMG_3544` (65.0 UNGRADABLE), `IMG_3545` (65.0 UNGRADABLE), `IMG_3549` (88.0 RECAPTURE), `IMG_3553` (88.0 RECAPTURE), `IMG_3555` (88.0 RECAPTURE), `IMG_3556` (88.0 RECAPTURE), `IMG_3560` (100.0 GOOD_QUALITY) | **PASS** (7/7 exact match) |
| Frontend Static Mounts | `/`, `/eye-scanner/`, `/eye-scanner/styles.css`, `/eye-scanner/app.js`, `/src/rppg/heartbeat/pulse-studio/index.html`, `face_landmarker.task` → `200` | **PASS** |

## Not Automated / Manual Verification Required
- **Live Camera rPPG Measurement:** Real webcam face-tracking and live heart-rate measurement require an interactive browser session with physical camera permissions (`getUserMedia`).
- **Live Browser Rendering:** Visual layout of both iframes (`#/eye-scanner` and `#/rppg-scanner`) should be confirmed manually in Chrome/Safari at `http://127.0.0.1:8000`.
