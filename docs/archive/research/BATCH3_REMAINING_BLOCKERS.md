# Batch 3 Remaining Blockers

**Date:** 2026-12-16

1. **Medical Imaging Model Weights (`Model not configured`):** `torch`, `monai`, `torchxrayvision`, and `pydicom` are not installed, and no specialist weights are downloaded. All 3 imaging modalities remain transparently `not_configured`.
2. **ML Risk Calibration Datasets (`Dataset unavailable`):** No credentialed Indian outpatient or PhysioNet (MIMIC-IV/eICU) datasets are available for ML probability calibration.
3. **Human Clinical Review (`Requires human clinical review`):** IDRS, BP screening, CVD factor screening, and imaging intake workflows require formal clinician review before any real-world clinical deployment.
4. **Scope Guard:** Phase 6 (full recommendation orchestration) and Phase 7 (production deployment hardening) remain paused pending Batch 4 approval.
