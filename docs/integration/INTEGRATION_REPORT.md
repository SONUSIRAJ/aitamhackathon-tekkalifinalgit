# INTEGRATION_REPORT.md

## Source of Truth Mapping

| Component | Source Archive | Integrated Location |
|---|---|---|
| Main Application | `full working project.zip` (`untitled folder/`) | Project root (`src/`, `backend/`, `database/`, `public/`, `tests/`) |
| Touchless HR (Pulse Studio v2) | `TOUCHLESS_HR_PULSE_STUDIO.zip` | `src/rppg/` (frontend, WASM, ORT, `face_landmarker.task`, `studio/`) + `GET /api/rppg/measurements` in `backend/app/routers/api.py` |
| Eye Scanner (EYE Research Prototype) | `eye scanner .zip` (`eye /`) | `eye_scanner/` (`src/`, `web_app/`, `samples/`, `data/models/`, `research/`, `tests/`) + `backend/app/routers/eye_scanner_api.py` + `src/pages/EyeScannerPage.js` |

## Integration Decisions Implemented

1. **UI Preservation via Iframe Isolation:**
   - **Main Project:** Existing sidebar, header, dashboard, and all feature pages preserved untouched.
   - **Pulse Studio v2:** Preserved original prebuilt bundle and `TouchlessScannerPage.js` inside `#/rppg-scanner` with `isPulseStudioMounted()` / `updateTouchlessScannerHistory()` preventing camera teardown on store updates.
   - **Eye Scanner:** Preserved original `web_app/` (`index.html`, `styles.css`, `app.js`) served at `/eye-scanner/` inside a seamless same-origin iframe from `#/eye-scanner`. Asset paths were updated from `/static/*` to `./*`. Zero CSS/JS leakage.

2. **Authentication Integration (Eye Scanner):**
   - `backend/app/routers/eye_scanner_api.py` protects every Eye Scanner endpoint with router-level `Depends(get_current_user)` (the existing SUB ROSA session token / role auth system).
   - No separate login system was created.
   - `eye_scanner/web_app/app.js` attaches `Authorization: Bearer <token>` and `X-Demo-Role: <role>` to all `fetch()` calls, XHR uploads (`postWithProgress`), and protected artifact `<img>` elements (fetched as authenticated Blobs).
   - Audit logging (`log_audit`) is recorded for analysis endpoints.

3. **Route Conflict Resolution:**
   - Only `GET /api/health` conflicted between the main project and Eye Scanner. Main project keeps `/api/health`; Eye Scanner health is exposed at `/api/eye/health`.
   - Added missing `GET /api/rppg/measurements` endpoint to `backend/app/routers/api.py` for full Pulse Studio v2 history sync.

4. **Database Compatibility:**
   - Both Main Project and Pulse Studio v2 share the exact same 16-column `vital_measurements` SQLite table schema (`backend/runtime_data/subrosa.db`). Zero schema changes or migrations were required.
   - Eye Scanner uses JSON file history (`eye_scanner/data/app_history/history.json`) and local disk artifacts (`eye_scanner/data/app_uploads/`, `eye_scanner/data/app_artifacts/`).

5. **Exclusions (Decision 1):**
   - Excluded: `eye /data/external/` raw training images (~3.33 GB), `B_Disease_Grading.zip` (202.6 MB), duplicate nested `Medical-hackathon-/`, `backend.zip`, broken `.venv`, and real `.env` files containing API keys.
   - Retained: All 3 trained `.pt` models (`retinal_dr_grading_best.pt`, `retinal_seg_best.pt`, `fives_vessel_unet_best.pt`), all 7 pilot `.heic` images, 5 tiny dataset audit metadata JSON/CSV files (so `/api/research/overview` and `/api/datasets/registry` work accurately), all MediaPipe/ORT WASM files, and `face_landmarker.task`.
