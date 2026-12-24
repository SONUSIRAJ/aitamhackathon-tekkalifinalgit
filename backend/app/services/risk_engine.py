"""
Early Disease Risk Intelligence Engine (Module E).

Deterministic, explainable clinical screening methods:
1. Indian Diabetes Risk Score (IDRS) — Mohan V. et al., JAPI 2005 (IDRS-Mohan-2005-v1).
2. Hypertension Screening — ISH/ICMR-aligned BP categorization with repeat-reading & crisis checks.
3. Cardiovascular Risk Screening — Non-lab & Lipid-aware factor screening (adult >= 18).

Never uses an LLM to invent disease percentages.
Abstains explicitly when required inputs are missing.
Persists immutable historical assessments in SQLite (`risk_assessments`).
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.db.sqlite_db import now_iso, sqlite_db


def _is_stale(iso_ts: str, max_days: int = 90) -> bool:
    if not iso_ts:
        return False
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).days > max_days
    except Exception:
        return False


def gather_patient_risk_inputs(patient_id: str) -> Dict[str, Any]:
    """Assemble authorized patient profile, vitals, lifestyle, family history, and labs with provenance."""
    out: Dict[str, Any] = {
        "sources": [],
        "stale_warnings": [],
        "recent_bp_readings": [],
    }
    with sqlite_db.connect() as conn:
        prof = conn.execute("SELECT age, sex_at_birth FROM patient_profiles WHERE patient_id = ?", (patient_id,)).fetchone()
        if prof:
            out["age"] = prof["age"]
            out["sex"] = prof["sex_at_birth"]
            out["sources"].append("patient_profiles")

        life = conn.execute("SELECT tobacco_use, physical_activity FROM lifestyle_records WHERE patient_id = ? ORDER BY updated_at DESC LIMIT 1", (patient_id,)).fetchone()
        if life:
            smk = str(life["tobacco_use"] or "").lower()
            out["smoker"] = smk in ("current", "yes", "daily", "smoker")
            out["physical_activity"] = life["physical_activity"]
            out["sources"].append("lifestyle_records")

        fam_rows = conn.execute("SELECT condition_name, relationship FROM family_histories WHERE patient_id = ?", (patient_id,)).fetchall()
        if fam_rows:
            diab_rels = [r for r in fam_rows if "diab" in str(r["condition_name"] or "").lower()]
            if len(diab_rels) >= 2:
                out["family_history_diabetes"] = "both_parents"
            elif len(diab_rels) == 1:
                out["family_history_diabetes"] = "one_parent"
            else:
                out["family_history_diabetes"] = "none"
            out["family_history_htn"] = any("hyperten" in str(r["condition_name"] or "").lower() or "bp" in str(r["condition_name"] or "").lower() for r in fam_rows)
            out["sources"].append("family_histories")

        conds = conn.execute("SELECT condition_name FROM conditions WHERE patient_id = ? AND clinical_status = 'Active'", (patient_id,)).fetchall()
        out["has_diabetes"] = any("diab" in str(r["condition_name"] or "").lower() for r in conds)

        vits = conn.execute(
            "SELECT measured_at, bp_systolic, bp_diastolic, bmi, device_source FROM vital_measurements WHERE patient_id = ? AND bp_systolic IS NOT NULL ORDER BY measured_at DESC LIMIT 5",
            (patient_id,),
        ).fetchall()
        if vits:
            out["systolic_bp"] = vits[0]["bp_systolic"]
            out["diastolic_bp"] = vits[0]["bp_diastolic"]
            out["bmi"] = vits[0]["bmi"]
            out["recent_bp_readings"] = [
                {"measured_at": v["measured_at"], "systolic": v["bp_systolic"], "diastolic": v["bp_diastolic"], "provenance": v["device_source"]}
                for v in vits
            ]
            out["sources"].append("vital_measurements")
            if _is_stale(vits[0]["measured_at"]):
                out["stale_warnings"].append(f"Latest BP reading ({vits[0]['measured_at'][:10]}) is over 90 days old.")

        try:
            chol = conn.execute(
                "SELECT numeric_value, collection_date FROM lab_results WHERE patient_id = ? AND normalized_test_name = 'Total Cholesterol' AND validation_status != 'invalid' ORDER BY collection_date DESC LIMIT 1",
                (patient_id,),
            ).fetchone()
            if chol and chol["numeric_value"] is not None:
                out["total_cholesterol_mg_dl"] = float(chol["numeric_value"])
                out["sources"].append("lab_results:Total Cholesterol")
        except Exception:
            pass
    return out


def assess_idrs(
    age: Optional[int],
    waist_cm: Optional[float],
    sex: Optional[str],
    physical_activity: Optional[str],
    family_history_diabetes: Optional[str],
) -> Dict[str, Any]:
    """
    Indian Diabetes Risk Score (IDRS): 0–100 (Mohan V. et al., JAPI 2005).
    Low < 30, Moderate 30–50, High >= 60.
    """
    missing: List[str] = []
    if age is None:
        missing.append("age")
    if waist_cm is None:
        missing.append("waist_cm")
    if not sex:
        missing.append("sex")
    if not physical_activity:
        missing.append("physical_activity")
    if not family_history_diabetes:
        missing.append("family_history_diabetes")

    base_meta = {
        "condition": "Type 2 Diabetes (IDRS Screening)",
        "method_version": "IDRS-Mohan-2005-v1",
        "source_reference": "Mohan V. et al., J Assoc Physicians India 2005;53:759-763",
        "assessment_date": now_iso(),
        "is_diagnosis": False,
        "applicability_limitations": "Screening score validated in Indian adult cohorts; not a diagnostic test or calibrated probability.",
    }
    if missing:
        return {
            **base_meta,
            "status": "insufficient_data",
            "abstained": True,
            "missing_inputs": missing,
            "inputs_used": {},
            "explanation": f"Cannot compute IDRS reliably without: {', '.join(missing)}.",
            "recommended_next_step": "Record the missing measurements above and re-run screening.",
        }

    score = 0
    reasons: List[str] = []

    if age >= 50:
        score += 30
        reasons.append("Age >= 50 (+30)")
    elif age >= 35:
        score += 20
        reasons.append("Age 35–49 (+20)")
    else:
        reasons.append("Age < 35 (+0)")

    is_female = str(sex).strip().lower() in ("female", "f")
    if is_female:
        if waist_cm >= 90:
            score += 20
            reasons.append("Waist >= 90 cm (+20)")
        elif waist_cm >= 80:
            score += 10
            reasons.append("Waist 80–89 cm (+10)")
    else:
        if waist_cm >= 100:
            score += 20
            reasons.append("Waist >= 100 cm (+20)")
        elif waist_cm >= 90:
            score += 10
            reasons.append("Waist 90–99 cm (+10)")

    act = str(physical_activity).strip().lower()
    if act in ("sedentary", "none", "low"):
        score += 30
        reasons.append("Sedentary / no exercise (+30)")
    elif act in ("mild", "light", "moderate"):
        score += 20
        reasons.append("Mild/moderate physical activity (+20)")
    elif act in ("regular_or_strenuous", "regular_exercise", "strenuous_work"):
        score += 10
        reasons.append("Regular exercise OR strenuous work (+10)")
    else:
        reasons.append("Regular vigorous exercise + strenuous work (+0)")

    fam = str(family_history_diabetes).strip().lower()
    if fam in ("both", "both_parents"):
        score += 20
        reasons.append("Both parents have diabetes (+20)")
    elif fam in ("one", "one_parent", "yes"):
        score += 10
        reasons.append("One parent has diabetes (+10)")

    tier = "High" if score >= 60 else "Moderate" if score >= 30 else "Low"
    next_step = (
        "Discuss fasting blood glucose / HbA1c testing with a doctor."
        if score >= 30
        else "Maintain healthy activity and routine preventive checkups."
    )
    return {
        **base_meta,
        "status": "completed",
        "abstained": False,
        "score": score,
        "max_score": 100,
        "risk_tier": tier,
        "inputs_used": {"age": age, "sex": sex, "waist_cm": waist_cm, "physical_activity": physical_activity, "family_history_diabetes": family_history_diabetes},
        "missing_inputs": [],
        "reasons": reasons,
        "explanation": f"IDRS score is {score}/100 ({tier} screening risk). Screening only — not a diagnosis.",
        "recommended_next_step": next_step,
    }


def assess_hypertension_risk(
    systolic_bp: Optional[int],
    diastolic_bp: Optional[int],
    age: Optional[int],
    bmi: Optional[float] = None,
    family_history_htn: bool = False,
    repeat_readings_count: int = 1,
) -> Dict[str, Any]:
    missing = [k for k, v in (("systolic_bp", systolic_bp), ("diastolic_bp", diastolic_bp), ("age", age)) if v is None]
    base_meta = {
        "condition": "Hypertension Screening",
        "method_version": "BP-Screen-Rule-v1",
        "source_reference": "Indian Guidelines on Hypertension / ISH Global Practice Guidelines",
        "assessment_date": now_iso(),
        "is_diagnosis": False,
        "applicability_limitations": "Rule-based BP screening; never diagnoses hypertension from a single unverified reading.",
    }
    if missing:
        return {
            **base_meta,
            "status": "insufficient_data",
            "abstained": True,
            "missing_inputs": missing,
            "inputs_used": {},
            "explanation": f"Cannot assess blood pressure category without: {', '.join(missing)}.",
            "recommended_next_step": "Record resting systolic and diastolic BP.",
        }

    if systolic_bp <= diastolic_bp:
        return {
            **base_meta,
            "status": "invalid_input",
            "abstained": True,
            "missing_inputs": [],
            "inputs_used": {"systolic_bp": systolic_bp, "diastolic_bp": diastolic_bp},
            "explanation": "Implausible BP reading (systolic <= diastolic). Please re-measure.",
            "recommended_next_step": "Repeat BP measurement after 5 minutes of quiet rest.",
        }

    reasons: List[str] = [f"BP reading {systolic_bp}/{diastolic_bp} mmHg (readings considered: {repeat_readings_count})"]
    urgent = False
    if systolic_bp >= 180 or diastolic_bp >= 120:
        tier = "Severe / Hypertensive Crisis Range"
        urgent = True
    elif systolic_bp >= 140 or diastolic_bp >= 90:
        tier = "Elevated / Stage 2 Range"
    elif systolic_bp >= 130 or diastolic_bp >= 80:
        tier = "Borderline / Stage 1 Range"
    elif systolic_bp >= 120:
        tier = "Elevated"
    else:
        tier = "Normal Range"

    if bmi is not None and bmi >= 25.0:
        reasons.append(f"BMI {bmi:.1f} (>= 25 increases cardiometabolic risk)")
    if family_history_htn:
        reasons.append("Family history of hypertension")

    next_step = (
        "Seek prompt/urgent medical evaluation, especially if chest pain, headache, or vision changes are present."
        if urgent
        else "Confirm with repeated resting BP measurements on separate days and discuss with your clinician."
    )
    return {
        **base_meta,
        "status": "completed",
        "abstained": False,
        "risk_tier": tier,
        "urgent_escalation": urgent,
        "inputs_used": {"systolic_bp": systolic_bp, "diastolic_bp": diastolic_bp, "age": age, "bmi": bmi, "repeat_readings_count": repeat_readings_count},
        "missing_inputs": [],
        "reasons": reasons,
        "explanation": f"Reading falls in {tier}. A single reading is not a diagnosis of hypertension.",
        "recommended_next_step": next_step,
    }


def assess_cvd_risk(
    age: Optional[int],
    sex: Optional[str],
    systolic_bp: Optional[int],
    smoker: Optional[bool],
    has_diabetes: Optional[bool],
    total_cholesterol_mg_dl: Optional[float] = None,
) -> Dict[str, Any]:
    missing = []
    if age is None:
        missing.append("age")
    if not sex:
        missing.append("sex")
    if systolic_bp is None:
        missing.append("systolic_bp")
    if smoker is None:
        missing.append("smoker")
    if has_diabetes is None:
        missing.append("has_diabetes")

    variant = "laboratory_aware" if total_cholesterol_mg_dl is not None else "non_laboratory"
    base_meta = {
        "condition": "Cardiovascular Risk Screening",
        "method_version": f"CVD-Heuristic-Factor-Screen-{variant}-v1",
        "source_reference": "WHO South Asia CVD Risk Factors (heuristic factor screen; not a calibrated probability)",
        "assessment_date": now_iso(),
        "is_diagnosis": False,
        "applicability_limitations": "Heuristic factor screen for adults 18–79; does not output a calibrated 10-year probability.",
    }
    if missing:
        return {
            **base_meta,
            "status": "insufficient_data",
            "abstained": True,
            "missing_inputs": missing,
            "inputs_used": {},
            "explanation": f"Insufficient data for cardiovascular screening; missing: {', '.join(missing)}.",
            "recommended_next_step": "Complete missing cardiovascular risk inputs.",
        }

    if age < 18 or age > 79:
        return {
            **base_meta,
            "status": "not_applicable",
            "abstained": True,
            "missing_inputs": [],
            "inputs_used": {"age": age},
            "explanation": "Adult cardiovascular risk screening applies to individuals aged 18–79 years.",
            "recommended_next_step": "Consult a specialist for age-appropriate assessment.",
        }

    points = 0
    reasons: List[str] = []
    if age >= 60:
        points += 3
        reasons.append("Age >= 60")
    elif age >= 45:
        points += 2
        reasons.append("Age 45–59")
    if systolic_bp >= 140:
        points += 2
        reasons.append("Systolic BP >= 140 mmHg")
    elif systolic_bp >= 130:
        points += 1
        reasons.append("Systolic BP 130–139 mmHg")
    if smoker:
        points += 2
        reasons.append("Current smoking")
    if has_diabetes:
        points += 2
        reasons.append("Diabetes history")
    if total_cholesterol_mg_dl is not None and total_cholesterol_mg_dl >= 240:
        points += 2
        reasons.append(f"Total cholesterol {total_cholesterol_mg_dl} mg/dL (>= 240)")

    tier = "High" if points >= 5 else "Moderate" if points >= 3 else "Low"
    return {
        **base_meta,
        "status": "completed",
        "abstained": False,
        "variant": variant,
        "risk_tier": tier,
        "inputs_used": {"age": age, "sex": sex, "systolic_bp": systolic_bp, "smoker": smoker, "has_diabetes": has_diabetes, "total_cholesterol_mg_dl": total_cholesterol_mg_dl},
        "missing_inputs": [],
        "reasons": reasons or ["No major modifiable risk flags entered"],
        "explanation": f"Non-diagnostic cardiovascular factor tier: {tier} ({variant}).",
        "recommended_next_step": "Discuss lipid profile and preventive heart health with your doctor." if tier != "Low" else "Maintain heart-healthy lifestyle and periodic BP/lipid checks.",
    }


def save_risk_assessments(patient_id: str, assessments: List[Dict[str, Any]], sources: List[str]) -> List[str]:
    ids: List[str] = []
    ts = now_iso()
    with sqlite_db.connect() as conn:
        for a in assessments:
            aid = f"rsk-{secrets.token_hex(6)}"
            ids.append(aid)
            conn.execute(
                """
                INSERT INTO risk_assessments
                (assessment_id, patient_id, condition, method_version, input_snapshot_json, result_json, sources_json, missing_info_json, limitations, validation_status, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    aid,
                    patient_id,
                    str(a.get("condition") or ""),
                    str(a.get("method_version") or "v1"),
                    json.dumps(a.get("inputs_used") or {}),
                    json.dumps({k: a.get(k) for k in ("status", "abstained", "score", "risk_tier", "explanation", "recommended_next_step") if k in a}),
                    json.dumps(sources),
                    json.dumps(a.get("missing_inputs") or []),
                    str(a.get("applicability_limitations") or ""),
                    "screening_only",
                    ts,
                ),
            )
    return ids


def list_risk_assessments(patient_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM risk_assessments WHERE patient_id = ? ORDER BY created_at DESC LIMIT ?",
            (patient_id, limit),
        ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "assessment_id": r["assessment_id"],
            "patient_id": r["patient_id"],
            "condition": r["condition"],
            "method_version": r["method_version"],
            "inputs": json.loads(r["input_snapshot_json"] or "{}"),
            "result": json.loads(r["result_json"] or "{}"),
            "sources": json.loads(r["sources_json"] or "[]"),
            "missing_info": json.loads(r["missing_info_json"] or "[]"),
            "limitations": r["limitations"],
            "validation_status": r["validation_status"],
            "created_at": r["created_at"],
        })
    return out
