# Clinical Logic Validation Report

**Date:** 2026-12-16

> **Important:** Software test passes confirm deterministic code execution only. They do **not** constitute clinical validation.

---

## 1. Indian Diabetes Risk Score (IDRS) — `risk_engine.py::assess_idrs`
- **Reference:** Mohan V. et al., *J Assoc Physicians India* (2005).
- **Verified Scoring Brackets:**
  - **Age:** `<35` (+0), `35–49` (+20), `>=50` (+30).
  - **Waist Circumference:** Female `<80` (+0), `80–89` (+10), `>=90` (+20); Male `<90` (+0), `90–99` (+10), `>=100` (+20).
  - **Physical Activity:** `sedentary`/`none`/`low` (+30), `mild`/`light`/`moderate` (+20), `regular_or_strenuous`/`regular_exercise`/`strenuous_work` (+10), vigorous+strenuous (+0).
  - **Family History:** None (+0), one parent (+10), both parents (+20).
- **Risk Tiers:** `<30` Low, `30–50` Moderate, `>=60` High.
- **Abstention:** Returns `status: "insufficient_data"`, `abstained: True`, and lists `missing_inputs` if any required input is missing.
- **Status:** **Verified working** in unit tests; **Requires clinical validation** on target patient cohorts.

## 2. Hypertension Screening — `risk_engine.py::assess_hypertension_risk`
- **Classification:** **Screening rule** (not a longitudinal risk prediction model).
- **Thresholds:** `<120/<80` Normal Range; `120–129/<80` Elevated; `130–139/80–89` Borderline/Stage 1 Range; `>=140/>=90` Elevated/Stage 2 Range.
- **Clinical Safeguard:** Explicitly states single/logged readings do not diagnose hypertension and require repeated resting BP measurements + clinician review.
- **Status:** **Verified working**; **Requires clinical validation**.

## 3. Cardiovascular Risk Screening — `risk_engine.py::assess_cvd_risk`
- **Classification:** **Heuristic factor-count screening rule** (NOT a calibrated WHO/Framingham probability).
- **Eligibility:** Enforces `age >= 18` (`status: "not_applicable"`, `abstained: True` for minors).
- **Abstention:** Abstains if `age`, `sex`, `systolic_bp`, `smoker`, or `has_diabetes` is missing.
- **Limitation:** Does not output calibrated 10-year CVD percentages; **Requires clinical validation** or replacement with official WHO South Asia risk charts.

## 4. Adaptive Symptom Interview — `symptom_interview.py`
- **Safety Priority:** Runs `check_multilingual_emergency` + `_check_combination_red_flags` *before* routine questioning on both start and every answer.
- **Verified Working:** Duration extraction, severity extraction, negation detection, EN/HI/TE question trees, no repeated questions, contradiction note, 2-hour TTL.
- **Limitation:** In-memory only (lost on server restart); **Requires clinical review** of question trees and combination red flags.

## 5. Medical Image Intelligence — `image_intelligence.py`
- **Verified Working:** Format (`PNG`/`JPG`/`WEBP`), minimum `224x224` resolution, 10 MB size limit, strict modality gating (`skin_photo`, `retinal_photo`, `chest_xray`).
- **Not Implemented:** No clinical vision / MONAI model weights are downloaded or running locally (`model_status: "not_configured"`). Zero simulated findings are returned.
