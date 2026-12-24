"""
SUB ROSA Early Risk & Progress Aggregation Service.

Aggregates authenticated patient records across SQLite tables into:
  - Patient overview & honest record-completeness indicator
  - Saved risk assessments (never inventing disease probabilities)
  - Guideline-based Personalized Checkup Planner
  - Date-filtered Health Progress & Trends (real readings only, unit-normalized)
  - Complete Health Timeline (chronological, expandable source records)
  - 7-section Medical Information Summary with provenance labels
  - Missing Information gaps with explanations & update targets
  - Progress Insights & Next Steps + patient-confirmed follow-up plan
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.db.sqlite_db import sqlite_db
from app.services.lab_report_scanner.lab_intelligence import convert_lab_unit
from app.services.risk_engine import gather_patient_risk_inputs, list_risk_assessments


def _parse_iso_date(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        if len(s) == 10:
            return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if s.endswith("Z"):
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _date_label(value: Optional[str]) -> str:
    dt = _parse_iso_date(value)
    return dt.strftime("%Y-%m-%d") if dt else str(value or "")[:10]


def _resolve_date_window(
    range_key: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[Optional[datetime], Optional[datetime]]:
    now = datetime.now(timezone.utc)
    rk = (range_key or "3M").upper()
    if rk == "CUSTOM":
        return _parse_iso_date(start_date), _parse_iso_date(end_date)
    days_map = {
        "1W": 7,
        "1M": 30,
        "3M": 90,
        "6M": 180,
        "1Y": 365,
    }
    if rk in days_map:
        return now - timedelta(days=days_map[rk]), now
    return None, None


def _in_window(ts: Optional[str], start_dt: Optional[datetime], end_dt: Optional[datetime]) -> bool:
    if not start_dt and not end_dt:
        return True
    dt = _parse_iso_date(ts)
    if not dt:
        return False
    if start_dt and dt < start_dt:
        return False
    if end_dt:
        # Inclusive of end_dt day
        end_inclusive = end_dt + timedelta(days=1) if end_dt.hour == 0 and end_dt.minute == 0 else end_dt
        if dt > end_inclusive:
            return False
    return True


def _format_glucose_context(context: Optional[str]) -> str:
    ctx = str(context or "").strip().lower()
    mapping = {
        "fasting": "Fasting",
        "before_breakfast": "Before Breakfast",
        "after_breakfast": "After Breakfast",
        "before_lunch": "Before Lunch",
        "after_lunch": "After Lunch",
        "before_dinner": "Before Dinner",
        "after_dinner": "After Dinner",
        "bedtime": "Bedtime",
    }
    if ctx in mapping:
        return mapping[ctx]
    if "fasting" in ctx:
        return "Fasting"
    if "post" in ctx or "after" in ctx:
        return "Post-meal"
    return str(context or "Glucose").replace("_", " ").title()


def _normalize_glucose_context_group(context: Optional[str]) -> str:
    ctx = str(context or "").strip().lower()
    if "fasting" in ctx or ctx.startswith("before_"):
        return "fasting_premeal"
    if "after_" in ctx or "post" in ctx or "bedtime" in ctx:
        return "postmeal"
    return ctx or "general"


def _compute_glucose_trend(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    if len(points) < 2:
        return {
            "status": "insufficient_data",
            "delta": None,
            "percent_change": None,
            "latest_value": points[-1]["value"] if points else None,
            "latest_date": points[-1]["date"] if points else None,
        }

    # Prefer comparing fasting/pre-meal readings across separate dates so post-meal spikes never read as worsening
    fasting_pts = [p for p in points if _normalize_glucose_context_group(p.get("label")) == "fasting_premeal"]
    fasting_dates = {p["date"] for p in fasting_pts}
    if len(fasting_pts) >= 2 and len(fasting_dates) >= 2:
        t = _compute_trend(fasting_pts, lower_is_better=True)
        t["latest_value"] = points[-1]["value"]
        t["latest_date"] = points[-1]["date"]
        t["context_note"] = "Fasting trend across separate dates"
        return t

    # Otherwise try any consistent context across >= 2 separate dates
    by_group: Dict[str, List[Dict[str, Any]]] = {}
    for p in points:
        grp = _normalize_glucose_context_group(p.get("label"))
        by_group.setdefault(grp, []).append(p)
    for grp, grp_pts in by_group.items():
        if len(grp_pts) >= 2 and len({p["date"] for p in grp_pts}) >= 2:
            t = _compute_trend(grp_pts, lower_is_better=True)
            t["latest_value"] = points[-1]["value"]
            t["latest_date"] = points[-1]["date"]
            t["context_note"] = f"Comparable {grp.replace('_', ' ')} trend across separate dates"
            return t

    # Same-day or mismatched fasting vs post-meal readings: do not flag a normal post-meal rise as worsening
    groups_present = {_normalize_glucose_context_group(p.get("label")) for p in points}
    dates_present = {p["date"] for p in points}
    note = (
        "Same-day fasting vs. post-meal readings (not flagged as worsening)"
        if len(groups_present) > 1 or len(dates_present) < 2
        else "Insufficient separate-day readings"
    )
    return {
        "status": "mixed_context" if len(groups_present) > 1 else "insufficient_data",
        "delta": None,
        "percent_change": None,
        "latest_value": points[-1]["value"],
        "latest_date": points[-1]["date"],
        "context_note": note,
    }


def _compute_trend(points: List[Dict[str, Any]], lower_is_better: bool = True) -> Dict[str, Any]:
    if len(points) < 2:
        return {
            "status": "insufficient_data",
            "delta": None,
            "percent_change": None,
            "latest_value": points[-1]["value"] if points else None,
            "latest_date": points[-1]["date"] if points else None,
        }
    first = float(points[0]["value"])
    latest = float(points[-1]["value"])
    delta = round(latest - first, 2)
    pct = round((delta / abs(first)) * 100.0, 1) if first else None
    rel = abs(delta) / (abs(first) or 1.0)
    if rel < 0.03:
        status = "stable"
    elif lower_is_better:
        status = "improving" if delta < 0 else "worsening"
    else:
        status = "improving" if delta > 0 else "worsening"
    return {
        "status": status,
        "delta": delta,
        "percent_change": pct,
        "latest_value": latest,
        "latest_date": points[-1]["date"],
    }


def _days_since(ts: Optional[str]) -> Optional[int]:
    dt = _parse_iso_date(ts)
    if not dt:
        return None
    return max(0, (datetime.now(timezone.utc) - dt).days)


def build_risk_progress_summary(
    patient_id: str,
    range_key: str = "3M",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    start_dt, end_dt = _resolve_date_window(range_key, start_date, end_date)
    risk_inputs = gather_patient_risk_inputs(patient_id)
    saved_risks = list_risk_assessments(patient_id, limit=25)

    with sqlite_db.connect() as conn:
        profile_row = conn.execute(
            "SELECT * FROM patient_profiles WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
        profile = dict(profile_row) if profile_row else {}

        med_histories = [dict(r) for r in conn.execute("SELECT * FROM medical_histories WHERE patient_id = ? ORDER BY updated_at DESC", (patient_id,)).fetchall()]
        conditions = [dict(r) for r in conn.execute("SELECT * FROM conditions WHERE patient_id = ?", (patient_id,)).fetchall()]
        allergies = [dict(r) for r in conn.execute("SELECT * FROM allergies WHERE patient_id = ?", (patient_id,)).fetchall()]
        medications = [dict(r) for r in conn.execute("SELECT * FROM medications WHERE patient_id = ? ORDER BY status ASC, start_date DESC", (patient_id,)).fetchall()]
        family_histories = [dict(r) for r in conn.execute("SELECT * FROM family_histories WHERE patient_id = ?", (patient_id,)).fetchall()]
        lifestyle = [dict(r) for r in conn.execute("SELECT * FROM lifestyle_records WHERE patient_id = ? ORDER BY updated_at DESC", (patient_id,)).fetchall()]
        vitals = [dict(r) for r in conn.execute("SELECT * FROM vital_measurements WHERE patient_id = ? ORDER BY measured_at ASC", (patient_id,)).fetchall()]
        glucose_rows = [dict(r) for r in conn.execute("SELECT * FROM glucose_readings WHERE patient_id = ? ORDER BY measured_at ASC", (patient_id,)).fetchall()]
        lab_rows = [
            dict(r)
            for r in conn.execute(
                """SELECT lr.*, COALESCE(lr.collection_date, lrs.created_at, lr.created_at) AS effective_date
                   FROM lab_results lr
                   LEFT JOIN lab_report_scans lrs ON lr.scan_id = lrs.id
                   WHERE lr.patient_id = ? AND lr.validation_status != 'invalid'
                   ORDER BY effective_date ASC""",
                (patient_id,),
            ).fetchall()
        ]
        documents = [dict(r) for r in conn.execute("SELECT * FROM medical_documents WHERE patient_id = ? ORDER BY uploaded_at DESC", (patient_id,)).fetchall()]
        symptoms = [dict(r) for r in conn.execute("SELECT * FROM symptoms_entries WHERE patient_id = ? ORDER BY recorded_date DESC", (patient_id,)).fetchall()]
        appointments = [dict(r) for r in conn.execute("SELECT * FROM appointments WHERE patient_id = ? ORDER BY scheduled_at DESC", (patient_id,)).fetchall()]
        follow_ups = [dict(r) for r in conn.execute("SELECT * FROM follow_ups WHERE patient_id = ?", (patient_id,)).fetchall()]

    # Latest assessment per condition
    latest_by_condition: Dict[str, Dict[str, Any]] = {}
    for item in saved_risks:
        cond = item.get("condition") or "Assessment"
        if cond not in latest_by_condition:
            latest_by_condition[cond] = item

    # Missing information detection (never treats missing data as negative or normal)
    missing_items: List[Dict[str, Any]] = []
    if risk_inputs.get("age") is None:
        missing_items.append({
            "id": "missing-age",
            "title": "Date of Birth / Age",
            "why_it_matters": "Age is required for IDRS diabetes screening and cardiovascular risk stratification.",
            "target_route": "profile",
            "field_key": "date_of_birth",
        })
    if risk_inputs.get("bmi") is None:
        missing_items.append({
            "id": "missing-bmi",
            "title": "Height, Weight & BMI",
            "why_it_matters": "BMI informs metabolic and cardiovascular screening thresholds.",
            "target_route": "profile",
            "field_key": "bmi",
        })
    if risk_inputs.get("waist_cm") is None:
        missing_items.append({
            "id": "missing-waist",
            "title": "Waist Circumference",
            "why_it_matters": "Indian Diabetes Risk Score (IDRS) uses waist circumference for central adiposity scoring.",
            "target_route": "early-risk",
            "field_key": "waist_cm",
        })
    if risk_inputs.get("systolic_bp") is None or risk_inputs.get("diastolic_bp") is None:
        missing_items.append({
            "id": "missing-bp",
            "title": "Blood Pressure Reading",
            "why_it_matters": "Recent systolic and diastolic BP readings are needed for hypertension and CVD screening.",
            "target_route": "profile",
            "field_key": "blood_pressure",
        })
    has_recent_labs = len(lab_rows) > 0
    if not has_recent_labs:
        missing_items.append({
            "id": "missing-labs",
            "title": "Laboratory Results (HbA1c / Lipid Profile)",
            "why_it_matters": "Lab values validate blood sugar and cholesterol trends rather than relying on symptoms alone.",
            "target_route": "medical-records",
            "field_key": "lab_reports",
        })
    if not family_histories:
        missing_items.append({
            "id": "missing-family",
            "title": "Family Medical History",
            "why_it_matters": "First-degree family history of diabetes, hypertension, or heart disease shifts screening intervals.",
            "target_route": "profile",
            "field_key": "family_history",
        })
    if not lifestyle:
        missing_items.append({
            "id": "missing-lifestyle",
            "title": "Lifestyle & Physical Activity",
            "why_it_matters": "Activity level, diet, and smoking status directly affect diabetes and cardiovascular risk calculations.",
            "target_route": "profile",
            "field_key": "lifestyle",
        })

    completeness_checks = 7
    present_checks = completeness_checks - len(missing_items)
    completeness_pct = round((present_checks / completeness_checks) * 100)

    # Metric time series (strictly real records, date-filtered, deduplicated by date+value+context)
    glucose_points: List[Dict[str, Any]] = []
    seen_glucose = set()
    for g in glucose_rows:
        dt_str = g.get("measured_at")
        if not _in_window(dt_str, start_dt, end_dt):
            continue
        val = g.get("value_mg_dl") if g.get("value_mg_dl") is not None else g.get("display_value")
        unit = "mg/dL" if g.get("value_mg_dl") is not None else (g.get("unit") or "mg/dL")
        conv = convert_lab_unit("Fasting Glucose", val, unit)
        if conv["canonical_value"] is not None:
            d_lbl = _date_label(dt_str)
            c_val = round(float(conv["canonical_value"]), 1)
            ctx_lbl = _format_glucose_context(g.get("context") or "Glucose")
            dedup_key = (d_lbl, c_val, ctx_lbl)
            if dedup_key in seen_glucose:
                continue
            seen_glucose.add(dedup_key)
            glucose_points.append({
                "date": d_lbl,
                "value": c_val,
                "unit": "mg/dL",
                "original_value": g.get("display_value") or val,
                "original_unit": g.get("unit") or unit,
                "source": g.get("source") or "glucose_tracker",
                "label": ctx_lbl,
            })
    for l in lab_rows:
        tname = l.get("normalized_test_name") or ""
        if "Glucose" in tname and l.get("numeric_value") is not None and _in_window(l.get("effective_date"), start_dt, end_dt):
            conv = convert_lab_unit(tname, l.get("numeric_value"), l.get("original_unit"))
            if conv["canonical_unit"] == "mg/dL" and conv["canonical_value"] is not None:
                d_lbl = _date_label(l.get("effective_date"))
                c_val = round(float(conv["canonical_value"]), 1)
                ctx_lbl = _format_glucose_context(tname)
                dedup_key = (d_lbl, c_val, ctx_lbl)
                if dedup_key in seen_glucose:
                    continue
                seen_glucose.add(dedup_key)
                glucose_points.append({
                    "date": d_lbl,
                    "value": c_val,
                    "unit": "mg/dL",
                    "original_value": l.get("numeric_value"),
                    "original_unit": l.get("original_unit"),
                    "source": "lab_report",
                    "label": ctx_lbl,
                })
    glucose_points.sort(key=lambda x: x["date"])

    bp_points: List[Dict[str, Any]] = []
    weight_points: List[Dict[str, Any]] = []
    for v in vitals:
        dt_str = v.get("measured_at")
        if not _in_window(dt_str, start_dt, end_dt):
            continue
        if v.get("bp_systolic") is not None and v.get("bp_diastolic") is not None:
            bp_points.append({
                "date": _date_label(dt_str),
                "value": int(v["bp_systolic"]),
                "diastolic": int(v["bp_diastolic"]),
                "unit": "mmHg",
                "source": v.get("device_source") or "vitals",
                "label": f"{int(v['bp_systolic'])}/{int(v['bp_diastolic'])} mmHg",
            })
        if v.get("weight_kg") is not None:
            weight_points.append({
                "date": _date_label(dt_str),
                "value": round(float(v["weight_kg"]), 1),
                "bmi": v.get("bmi"),
                "unit": "kg",
                "source": v.get("device_source") or "vitals",
                "label": f"{round(float(v['weight_kg']), 1)} kg",
            })

    cholesterol_points: List[Dict[str, Any]] = []
    hba1c_points: List[Dict[str, Any]] = []
    for l in lab_rows:
        tname = l.get("normalized_test_name") or ""
        dt_str = l.get("effective_date")
        if l.get("numeric_value") is None or not _in_window(dt_str, start_dt, end_dt):
            continue
        if tname in ("LDL Cholesterol", "Total Cholesterol"):
            conv = convert_lab_unit(tname, l.get("numeric_value"), l.get("original_unit"))
            if conv["canonical_unit"] == "mg/dL" and conv["canonical_value"] is not None:
                cholesterol_points.append({
                    "date": _date_label(dt_str),
                    "value": round(float(conv["canonical_value"]), 1),
                    "unit": "mg/dL",
                    "source": "lab_report",
                    "label": tname,
                })
        elif tname == "HbA1c":
            conv = convert_lab_unit("HbA1c", l.get("numeric_value"), l.get("original_unit"))
            if conv["canonical_unit"] == "%" and conv["canonical_value"] is not None:
                hba1c_points.append({
                    "date": _date_label(dt_str),
                    "value": round(float(conv["canonical_value"]), 2),
                    "unit": "%",
                    "source": "lab_report",
                    "label": "HbA1c",
                })

    metrics = {
        "blood_glucose": {
            "id": "blood_glucose",
            "title": "Blood Glucose",
            "unit": "mg/dL",
            "points": glucose_points,
            "trend": _compute_glucose_trend(glucose_points),
        },
        "blood_pressure": {
            "id": "blood_pressure",
            "title": "Blood Pressure (Systolic / Diastolic)",
            "unit": "mmHg",
            "points": bp_points,
            "trend": _compute_trend(bp_points, lower_is_better=True),
        },
        "weight_bmi": {
            "id": "weight_bmi",
            "title": "Weight & BMI",
            "unit": "kg",
            "points": weight_points,
            "trend": _compute_trend(weight_points, lower_is_better=True),
        },
        "cholesterol": {
            "id": "cholesterol",
            "title": "Cholesterol (LDL / Total)",
            "unit": "mg/dL",
            "points": cholesterol_points,
            "trend": _compute_trend(cholesterol_points, lower_is_better=True),
        },
        "hba1c": {
            "id": "hba1c",
            "title": "HbA1c",
            "unit": "%",
            "points": hba1c_points,
            "trend": _compute_trend(hba1c_points, lower_is_better=True),
        },
    }

    # Personalized Checkup Planner (guideline-justified)
    followup_texts = " ".join(str(f.get("text") or "").lower() for f in follow_ups)
    latest_hba1c = next((l for l in reversed(lab_rows) if l.get("normalized_test_name") == "HbA1c"), None)
    latest_lipid = next((l for l in reversed(lab_rows) if "Cholesterol" in (l.get("normalized_test_name") or "")), None)
    latest_kft = next((l for l in reversed(lab_rows) if l.get("normalized_test_name") in ("Creatinine", "eGFR")), None)
    latest_lft = next((l for l in reversed(lab_rows) if l.get("normalized_test_name") in ("ALT", "AST")), None)
    latest_bp_date = bp_points[-1]["date"] if bp_points else None

    cond_names = " ".join(str(c.get("condition_name") or "").lower() for c in conditions)
    med_names = " ".join(str(m.get("medication_name") or "").lower() for m in medications if m.get("status") == "active")
    fam_text = " ".join(str(f.get("condition_name") or "").lower() for f in family_histories)

    checkup_planner: List[Dict[str, Any]] = []

    # 1. HbA1c
    has_glycemic_factor = (
        (risk_inputs.get("age") or 0) >= 35
        or (risk_inputs.get("bmi") or 0) >= 25
        or "diabetes" in cond_names
        or "diabetes" in fam_text
        or any(p["value"] >= 100 for p in glucose_points)
    )
    if has_glycemic_factor:
        last_dt = _date_label(latest_hba1c.get("effective_date")) if latest_hba1c else ""
        days_old = _days_since(last_dt)
        status = "completed" if (days_old is not None and days_old <= 90) else ("due_now" if days_old is None or days_old > 180 else "upcoming")
        checkup_planner.append({
            "id": "chk-hba1c",
            "test_name": "HbA1c (Glycated Hemoglobin)",
            "why_recommended": "Evaluates 2–3 month average blood glucose to screen or monitor glycemic control.",
            "supporting_factor": "Age/BMI, glycemic readings, or diabetes family/medical history",
            "last_completed_date": last_dt or "Not recorded",
            "due_status": status,
            "suggested_action": "Schedule HbA1c test" if status == "due_now" else ("Repeat at 3–6 month interval" if status == "upcoming" else "Recent result on file"),
            "guideline_source": "ADA Standards of Care in Diabetes (2025) / ICMR-IDRS",
            "in_my_plan": "hba1c" in followup_texts,
        })

    # 2. Lipid Profile
    has_lipid_factor = (
        (risk_inputs.get("age") or 0) >= 20
        and (
            "diabetes" in cond_names
            or "hypertension" in cond_names
            or "heart" in fam_text
            or "atorvastatin" in med_names
            or "rosuvastatin" in med_names
            or any(p["value"] >= 130 for p in cholesterol_points)
        )
    ) or (risk_inputs.get("age") or 0) >= 35
    if has_lipid_factor:
        last_dt = _date_label(latest_lipid.get("effective_date")) if latest_lipid else ""
        days_old = _days_since(last_dt)
        status = "completed" if (days_old is not None and days_old <= 90) else ("due_now" if days_old is None or days_old > 365 else "upcoming")
        checkup_planner.append({
            "id": "chk-lipid",
            "test_name": "Lipid Profile (Total, LDL, HDL, Triglycerides)",
            "why_recommended": "Assesses cardiovascular lipid risk and statin response where applicable.",
            "supporting_factor": "Cardiometabolic profile, age, lipid history, or lipid-lowering therapy",
            "last_completed_date": last_dt or "Not recorded",
            "due_status": status,
            "suggested_action": "Discuss fasting lipid panel with clinician" if status == "due_now" else ("Plan routine follow-up lipid check" if status == "upcoming" else "Recent lipid panel on file"),
            "guideline_source": "ACC/AHA Primary Prevention of Cardiovascular Disease Guideline",
            "in_my_plan": "lipid" in followup_texts or "cholesterol" in followup_texts,
        })

    # 3. Blood Pressure Check
    bp_days = _days_since(latest_bp_date)
    bp_status = "completed" if (bp_days is not None and bp_days <= 30) else ("due_now" if bp_days is None or bp_days > 90 else "upcoming")
    checkup_planner.append({
        "id": "chk-bp",
        "test_name": "Blood Pressure Check",
        "why_recommended": "Monitors resting blood pressure for early hypertension detection and vascular risk.",
        "supporting_factor": "Recorded vitals / hypertension family or medical history",
        "last_completed_date": latest_bp_date or "Not recorded",
        "due_status": bp_status,
        "suggested_action": "Record resting BP reading" if bp_status == "due_now" else ("Continue periodic BP monitoring" if bp_status == "upcoming" else "Recent BP reading on file"),
        "guideline_source": "ACC/AHA High Blood Pressure Clinical Practice Guideline",
        "in_my_plan": "blood pressure" in followup_texts or "bp" in followup_texts,
    })

    # 4. Kidney Function Test (if diabetic/hypertensive/metformin/ARB)
    if "diabetes" in cond_names or "hypertension" in cond_names or "metformin" in med_names or "telmisartan" in med_names or "lisinopril" in med_names:
        last_dt = _date_label(latest_kft.get("effective_date")) if latest_kft else ""
        days_old = _days_since(last_dt)
        status = "completed" if (days_old is not None and days_old <= 180) else ("due_now" if days_old is None or days_old > 365 else "upcoming")
        checkup_planner.append({
            "id": "chk-kft",
            "test_name": "Kidney Function Test (Creatinine / eGFR)",
            "why_recommended": "Annual renal monitoring is recommended with diabetes, hypertension, or metformin/ARB therapy.",
            "supporting_factor": "Active condition or medication (e.g., Metformin / antihypertensive)",
            "last_completed_date": last_dt or "Not recorded",
            "due_status": status,
            "suggested_action": "Schedule annual KFT with clinician" if status == "due_now" else ("Upcoming annual KFT" if status == "upcoming" else "Recent renal function on file"),
            "guideline_source": "KDIGO Clinical Practice Guideline for CKD Evaluation",
            "in_my_plan": "kft" in followup_texts or "kidney" in followup_texts,
        })

    # 5. Liver Function Test (if statin active)
    if "atorvastatin" in med_names or "rosuvastatin" in med_names or "simvastatin" in med_names:
        last_dt = _date_label(latest_lft.get("effective_date")) if latest_lft else ""
        days_old = _days_since(last_dt)
        status = "completed" if (days_old is not None and days_old <= 180) else ("due_now" if days_old is None or days_old > 365 else "upcoming")
        checkup_planner.append({
            "id": "chk-lft",
            "test_name": "Liver Function Test (ALT / AST)",
            "why_recommended": "Baseline or clinician-directed liver enzyme monitoring for active statin therapy.",
            "supporting_factor": "Active statin medication on file",
            "last_completed_date": last_dt or "Not recorded",
            "due_status": status,
            "suggested_action": "Confirm with clinician if repeat LFT is needed" if status == "due_now" else "On file / upcoming",
            "guideline_source": "ACC/AHA Cholesterol Management Guideline",
            "in_my_plan": "lft" in followup_texts or "liver" in followup_texts,
        })

    # Complete Health Timeline
    timeline: List[Dict[str, Any]] = []
    for l in lab_rows[-12:]:
        dt_s = _date_label(l.get("effective_date"))
        tname = l.get("normalized_test_name") or l.get("original_test_name") or "Lab Test"
        val_txt = f"{l.get('original_value') or l.get('numeric_value')} {l.get('original_unit') or ''}".strip()
        timeline.append({
            "id": f"tl-lab-{l.get('id')}",
            "type": "lab_report",
            "type_label": "Lab Report",
            "title": f"{tname}: {val_txt}",
            "date": dt_s,
            "status": l.get("abnormality_status") or "recorded",
            "provenance": "clinician_confirmed" if l.get("verified_at") else "extracted",
            "summary": f"Reference: {l.get('reference_low') if l.get('reference_low') is not None else '—'} to {l.get('reference_high') if l.get('reference_high') is not None else '—'}",
            "details": l.get("original_ocr_text") or f"Extracted from lab scan {l.get('scan_id') or ''}",
        })
    for d in documents[:10]:
        timeline.append({
            "id": f"tl-doc-{d.get('id')}",
            "type": "document",
            "type_label": d.get("category") or "Document",
            "title": d.get("file_name") or "Medical Document",
            "date": _date_label(d.get("uploaded_at")),
            "status": d.get("processing_status") or "uploaded",
            "provenance": d.get("provenance") or "patient_provided",
            "summary": d.get("file_name") or "",
            "details": f"Category: {d.get('category') or 'General'} · File: {d.get('file_name') or '—'}",
        })
    for m in medications[:10]:
        timeline.append({
            "id": f"tl-med-{m.get('id')}",
            "type": "medication",
            "type_label": "Medication",
            "title": f"{m.get('medication_name')} {m.get('dosage') or ''}".strip(),
            "date": _date_label(m.get("start_date") or m.get("updated_at")),
            "status": m.get("status") or "active",
            "provenance": m.get("source") or "patient_provided",
            "summary": m.get("frequency") or "Scheduled dosage",
            "details": f"Status: {m.get('status') or 'active'} · Prescribed/Recorded: {m.get('start_date') or '—'}",
        })
    for s in symptoms[:10]:
        timeline.append({
            "id": f"tl-sym-{s.get('id')}",
            "type": "symptom",
            "type_label": "Symptom",
            "title": s.get("title") or "Symptom entry",
            "date": _date_label(s.get("recorded_date")),
            "status": s.get("severity") or "recorded",
            "provenance": s.get("provenance") or "patient_provided",
            "summary": s.get("notes") or f"Severity: {s.get('severity') or '—'}",
            "details": f"Recorded: {s.get('recorded_date') or '—'} · Duration: {s.get('duration') or '—'} · Notes: {s.get('notes') or 'None'}",
        })
    for a in appointments[:8]:
        timeline.append({
            "id": f"tl-apt-{a.get('id')}",
            "type": "checkup",
            "type_label": "Checkup / Visit",
            "title": f"{a.get('doctor_name') or a.get('title') or 'Clinician Visit'} ({a.get('specialization') or 'General'})",
            "date": _date_label(a.get("scheduled_at")),
            "status": a.get("status") or "scheduled",
            "provenance": "patient_provided",
            "summary": a.get("location") or a.get("notes") or "",
            "details": f"Scheduled: {a.get('scheduled_at') or '—'} · Mode: {a.get('visit_mode') or 'In-person'}",
        })
    for r in saved_risks[:8]:
        res = r.get("result") or {}
        timeline.append({
            "id": f"tl-risk-{r.get('id')}",
            "type": "risk_assessment",
            "type_label": "Risk Screening",
            "title": f"{r.get('condition')}: {res.get('risk_tier') or ('Insufficient Data' if res.get('abstained') else 'Screened')}",
            "date": _date_label(r.get("created_at")),
            "status": "abstained" if res.get("abstained") else "completed",
            "provenance": "evidence_supported",
            "summary": res.get("explanation") or "",
            "details": f"Method: {res.get('method_version') or 'Deterministic screening'}",
        })

    timeline.sort(key=lambda x: x.get("date") or "", reverse=True)

    # Summary KPIs
    active_risk_tiers = [
        (r.get("result") or {}).get("risk_tier", "")
        for r in latest_by_condition.values()
        if not (r.get("result") or {}).get("abstained")
    ]
    overall_risk = "Needs Assessment"
    if any("High" in t or "Crisis" in t or "Stage 2" in t for t in active_risk_tiers):
        overall_risk = "Elevated / High"
    elif any("Moderate" in t or "Elevated" in t or "Stage 1" in t for t in active_risk_tiers):
        overall_risk = "Moderate"
    elif active_risk_tiers:
        overall_risk = "Low"

    trend_statuses = [
        m["trend"]["status"]
        for m in metrics.values()
        if m["trend"]["status"] not in ("insufficient_data", "mixed_context")
    ]
    if not trend_statuses:
        progress_label = "Needs Attention" if any(m["trend"]["status"] == "mixed_context" for m in metrics.values()) else "Insufficient Data"
        if any(m["trend"]["status"] == "mixed_context" for m in metrics.values()):
            progress_label = "Mixed Contexts"
    elif all(s == "improving" for s in trend_statuses):
        progress_label = "Improving"
    elif any(s == "worsening" for s in trend_statuses) and any(s == "improving" for s in trend_statuses):
        progress_label = "Mixed Trends"
    elif any(s == "worsening" for s in trend_statuses):
        progress_label = "Needs Attention"
    else:
        progress_label = "Stable"

    due_now_count = sum(1 for c in checkup_planner if c["due_status"] == "due_now")
    records_analysed = len(lab_rows) + len(documents) + len(vitals) + len(medications) + len(saved_risks)

    return {
        "patient_id": patient_id,
        "patient_overview": {
            "full_name": profile.get("full_name") or "Patient",
            "patient_id": patient_id,
            "age": risk_inputs.get("age"),
            "gender": profile.get("gender") or risk_inputs.get("sex") or "—",
            "photo_url": profile.get("photo_url") or "",
            "blood_group": profile.get("blood_group") or "—",
            "bmi": risk_inputs.get("bmi"),
            "last_analysis_date": _date_label(saved_risks[0].get("created_at")) if saved_risks else None,
            "completeness_pct": completeness_pct,
            "present_checks": present_checks,
            "total_checks": completeness_checks,
        },
        "summary_cards": {
            "overall_risk": overall_risk,
            "checkups_due": due_now_count,
            "health_progress": progress_label,
            "records_analysed": records_analysed,
        },
        "risk_analysis": list(latest_by_condition.values()),
        "risk_history": saved_risks,
        "checkup_planner": checkup_planner,
        "metrics": metrics,
        "timeline": timeline,
        "medical_summary": {
            "medical_history": med_histories + conditions,
            "lab_reports": lab_rows[-15:],
            "medications": medications,
            "allergies": allergies,
            "family_history": family_histories,
            "lifestyle": lifestyle,
            "risk_assessments": saved_risks[:10],
        },
        "missing_information": missing_items,
        "follow_ups": follow_ups,
        "progress_insights": {
            "improving_metrics": [m["title"] for m in metrics.values() if m["trend"]["status"] == "improving"],
            "worsening_metrics": [m["title"] for m in metrics.values() if m["trend"]["status"] == "worsening"],
            "pending_checkups": [c for c in checkup_planner if c["due_status"] == "due_now"],
        },
        "clinical_disclaimer": (
            "Screening indicators and guideline checkup suggestions are informational aids, not confirmed diagnoses. "
            "Never start, stop, or adjust prescribed treatment without consulting a qualified clinician."
        ),
    }


def add_patient_followup_plan_item(
    patient_id: str,
    text: str,
    due_date: str = "",
    item_type: str = "Checkup Plan",
) -> Dict[str, Any]:
    fu_id = f"fu-{secrets.token_hex(5)}"
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO follow_ups (id, patient_id, item_type, text, due_date, provenance, approved_by_clinician, completed) VALUES (?,?,?,?,?,?,0,0)",
            (fu_id, patient_id, item_type, text.strip()[:300], due_date.strip()[:32], "patient_provided"),
        )
        conn.commit()
    return {
        "id": fu_id,
        "patient_id": patient_id,
        "item_type": item_type,
        "text": text.strip()[:300],
        "due_date": due_date.strip()[:32],
        "provenance": "patient_provided",
        "approved_by_clinician": 0,
        "completed": 0,
    }


def toggle_patient_followup_item(patient_id: str, followup_id: str, completed: bool) -> Optional[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "UPDATE follow_ups SET completed = ? WHERE id = ? AND patient_id = ?",
            (1 if completed else 0, followup_id, patient_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM follow_ups WHERE id = ?", (followup_id,)).fetchone()
        return dict(row) if row else None
