# Bug Fix & Engineering Audit Report

**Date:** 2026-12-16

| # | Bug / Issue | Root Cause | Fix Implemented | Verification |
|---|---|---|---|---|
| 1 | Local Ollama `qwen3.5:latest` & `qwen3:4b` timing out | `ollama_provider.py` sent `"think": "low"` + `num_predict=6144` even when `ollama_disable_thinking=True`, causing 70–170s speculative decode loops and VRAM contention on 16 GiB RAM. | Updated `_build_payload` to send `"think": False` and `max(512, max_tokens)` when `disable_thinking` is active. | Direct Ollama & `/api/assistant/query` dropped from >30s timeout to `3.8s–6.8s`. |
| 2 | `403 Access denied` for newly registered patients in AI Assistant | `AssistantQuery.patient_id` defaulted to `"PT-SR-0042"`, rejecting new patients whose IDs are `PT-...`. | Made `AssistantQuery.patient_id` `Optional[str] = None` and added `_resolve_assistant_patient_id` in `api.py`. | Registered fresh patient account and verified `200 OK` on `/api/assistant/query`. |
| 3 | Qdrant `BlockingIOError` on concurrent local clients | `PatientKnowledgeRAG` and `MedicalKnowledgeRAG` each instantiated separate `QdrantClient(path=...)` locks. | Added shared `_get_shared_qdrant_client()` singleton in `rag.py`. | `test_backend_api.py` + `test_v1_chat_assistant.py` passed cleanly. |
| 4 | `TypeError` on `set_approval_status` | `qdrant_client.set_payload` expects `points=models.Filter(...)`, not `points_selector=`. | Updated `set_approval_status` in `rag.py` to pass `points=...`. | Live `POST /api/rag/knowledge/{id}/approve` returned `200 OK`. |
| 5 | Missing Prescription Scanner OCR deps & `edge-tts` SSL cert on macOS Python 3.12 | `opencv-python-headless`, `paddleocr`, `paddlepaddle`, `rapidfuzz` were uninstalled; macOS Python 3.12 needed `SSL_CERT_FILE=certifi.where()`. | Installed packages and set `os.environ.setdefault("SSL_CERT_FILE", certifi.where())` in `voice_api.py`. | End-to-end scan (`0.998` conf) and EN/HI/TE TTS (`200 OK`) passed. |
| 6 | Duplicate old rPPG Heart Rate module alongside Pulse Studio | Old `HeartRatePage.js`, `cameraController.js`, `signalProcessor.js` remained next to `TouchlessScannerPage.js`. | Removed old rPPG files/routes and pointed all links to `#/rppg-scanner`. | `tests/test_rppg_heartbeat.mjs` + `tests/test_frontend_modules.mjs` (8/8) passed. |

## Remaining Known Gaps
- **Database engine:** Live persistence uses SQLite (`subrosa.db`), not MySQL; migrating to MySQL requires a MySQL driver (`pymysql`/`mysqlclient`) and connection adapter.
- **Medical Imaging Models:** `image_intelligence.py` enforces modality gating and quality checks, but specialized MONAI/clinical vision weights are **not** loaded locally (honestly reported as `not_configured`).
- **Clinical Validation:** IDRS/HTN/CVD rules and symptom trees are deterministic screening tools and require formal clinician review before any real-world clinical deployment.
