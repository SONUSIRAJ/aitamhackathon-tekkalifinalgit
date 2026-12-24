# Disease Risk Model Validation Report

**Date:** 2026-12-16

| Assessment | Method / Version | Validation Status | Formula / Rules Verified | Clinical Validation Status |
|---|---|---|---|---|
| **Type 2 Diabetes** | `IDRS-Mohan-2005-v1` | **Implemented and tested** | Age (`0/20/30`) + Sex-specific Waist (`0/10/20`) + Physical Activity (`0/10/20/30`) + Family History (`0/10/20`); Low `<30`, Moderate `30–50`, High `>=60`. | **Implemented but not clinically validated** on live patient cohorts (literature-derived rule). |
| **Hypertension** | `BP-Screen-Rule-v1` | **Implemented and tested** | `<120/<80` Normal; `120–129/<80` Elevated; `130–139/80–89` Stage 1; `>=140/>=90` Stage 2; `>=180/>=120` Crisis escalation; `systolic <= diastolic` rejected. | **Implemented but not clinically validated**; requires repeated readings for diagnosis. |
| **Cardiovascular** | `CVD-Heuristic-Factor-Screen-v1` | **Implemented and tested** | Adult `18–79` gate; non-lab vs lab (`Total Cholesterol >= 240`); Low `<3`, Moderate `3–4`, High `>=5` points. | **Implemented but not clinically validated**; NOT a calibrated WHO 10-year probability. |
| **ML Risk Models (PyHealth / OHDSI)** | N/A | **Not implemented** | Deferred due to missing local clinical EHR cohort data. | **Dataset unavailable**. |
