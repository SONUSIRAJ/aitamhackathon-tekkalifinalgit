# Clinical Validation Gaps

**Date:** 2026-12-16

| Feature | Software Tested | Medical Ref Verified | Clinician Reviewed | Clinically Validated | Notes |
|---|---|---|---|---|---|
| IDRS (`IDRS-Mohan-2005-v1`) | Yes | Yes | No | No | Literature scoring verified; requires prospective cohort validation. |
| Hypertension Screening (`BP-Screen-Rule-v1`) | Yes | Yes | No | No | Screening rule only; never diagnoses from one reading. |
| Cardiovascular Screen (`CVD-Heuristic-Factor-Screen-v1`) | Yes | Partial | No | No | Heuristic factor screen; **NOT** a calibrated WHO 10-year probability. |
| Adaptive Symptom Engine & Red Flags | Yes | Partial | No | No | Deterministic rules tested; requires clinician review of trees. |
| Lab Critical Rules & Trends | Yes | Partial | No | No | Adult panic thresholds only; paediatric/pregnancy ranges not differentiated. |
| Medical Image Intelligence | Yes (intake) | N/A | No | No | Specialist model weights `not_configured`. |
| Personalized Recommendations | Yes | Partial | No | No | Requires clinician sign-off on templates & specialty routing. |
