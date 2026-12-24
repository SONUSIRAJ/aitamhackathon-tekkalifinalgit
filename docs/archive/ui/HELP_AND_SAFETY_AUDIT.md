# Help & Safety Audit — SUB ROSA

**Date:** 2026-12-16

---

## 1. Findings from Source Inspection

- **`src/pages/HelpSupportPage.js`** previously contained outdated `SET 02` copy claiming the app was a synthetic-only frontend prototype and that *"Live Python OCR, RAG vector retrieval, Supabase RLS, and Discharge SMS are scheduled in subsequent phases."*
- **`src/pages/FollowUpPage.js`** described Discharge SMS as *"Live SMS gateway belongs to Phase 4 integration"* rather than clearly labeling it `Planned`.
- **`src/data/demoData.js`** (`PROVENANCE_META`) still labeled `evidence_supported` with `"(demo citations)"` even though Qdrant Medical RAG is operational.
- **Health Assistant Context Separation:** Project-documentation questions (e.g., asking about SUB ROSA features, Supabase, or provenance) previously routed into patient workspace and Medical RAG retrieval.

## 2. Audit Actions Completed

1. Created centralized feature-status & safety registries in `backend/app/services/feature_status.py` (exposed via `GET /api/system/features`) and `src/data/featureStatus.js`.
2. Redesigned `src/pages/HelpSupportPage.js` into **About & Safety Centre** covering all 9 required sections (About SUB ROSA, Innovation 01, Innovation 02, Medical Safety Limitations, 5 Provenance Labels, Current Feature Availability table, Data Privacy, Future Plans, and Team SUB ROSA / MVGR College of Engineering).
3. Updated `PROVENANCE_META` descriptions in `src/data/demoData.js` to match the exact 5 provenance definitions.
4. Added `is_project_info_query()` in `backend/app/services/assistant_adapter.py` and wired it into `backend/app/routers/api.py` so project-info questions retrieve project documentation only and never touch patient medical records or Qdrant patient collections.
5. Updated `src/pages/FollowUpPage.js` Discharge SMS card to match the centralized `Planned` status.
