# Batch 2 Remaining Blockers

**Date:** 2026-12-16

1. **Git Baseline Blocker:** `untitled folder/` is an untracked subfolder under `/Users/sonusiraj/Desktop/medical hackathon `. Created `.gitignore` inside `untitled folder/` to protect `.env`, `*.db`, and `backend/runtime_data/`, but initializing/committing a dedicated Git repository requires user decision.
2. **Database Engine:** Runtime uses SQLite (`backend/runtime_data/subrosa.db`), not MySQL.
3. **Clinical Validation:** Lab critical thresholds, LOINC mappings, adaptive symptom question trees, and combination red-flag rules require formal review by qualified clinicians.
4. **Scope Guard:** Phase 4 (ML risk calibration), Phase 5 (MONAI medical image models), and Phase 6/7 deployment remain paused pending Batch 3 approval.
