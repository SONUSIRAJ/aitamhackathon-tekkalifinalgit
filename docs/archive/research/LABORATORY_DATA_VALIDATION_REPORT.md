# Laboratory Data Validation Report

**Date:** 2026-12-16

- **Zero Invented Data:** `lab_extractor.py` and `lab_validator.py` never invent missing units or reference ranges. Abnormal values are retained and flagged (`high`, `low`, `uncertain`), never silently dropped.
- **Unit Safety:** `analyze_lab_history()` checks all units in the chronological series; if >1 distinct unit exists (e.g., `mg/dL` vs `mmol/L`), it returns `trend_direction: "incompatible_units"`, `delta: null`, and `unit_warning`.
- **Critical Value Rules:** `check_critical_value()` flags panic values (e.g. Hemoglobin `<= 7.0`, Platelets `<= 20.0`, Potassium `<= 2.5` or `>= 6.5`, Sodium `<= 120` or `>= 160`, Glucose `<= 45` or `>= 450`, Creatinine `>= 5.0`, eGFR `<= 15.0`).
- **Verification:** `tests/test_lab_report_engine.py` (12/12 passed) and `test_phase2_lab_intelligence_trends_and_critical` in `tests/test_clinical_intelligence.py` (passed).
- **Requires clinical validation:** Paediatric, pregnancy, and assay-specific critical thresholds are not yet differentiated.
