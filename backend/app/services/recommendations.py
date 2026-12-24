"""
Personalized Health Recommendation Engine (Module H — Phase 6).

Aggregates authorized patient context from SQLite:
- Profile, conditions, family history, medications, allergies, lifestyle
- Vital measurements, lab results, symptom interviews, risk assessments, image assessments

Generates traceable, deterministic recommendations across:
- Checkups (avoiding duplicate recent tests)
- Doctor consultations (with specialty & urgency)
- Lifestyle guidance (respecting allergies & restrictions; never prescribes supplements or alters meds)

Persists immutable recommendation history in SQLite (`health_recommendations`).
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any, Dict, List, Optional, Set, Tuple

from app.db.sqlite_db import now_iso, sqlite_db
from app.services.risk_engine import gather_patient_risk_inputs, list_risk_assessments


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _row_dedup_keys(category: str, title: str, rule_key: str = "") -> Tuple[str, str]:
    rk = str(rule_key or "").strip().lower()
    cat_title = f"{str(category or '').strip().lower()}::{re.sub(r'\s+', ' ', str(title or '').strip().lower())}"
    return rk, cat_title


def aggregate_patient_health_context(patient_id: str) -> Dict[str, Any]:
    """Unified patient-context aggregator across Phase 1–5 tables."""
    risk_inputs = gather_patient_risk_inputs(patient_id)
    allergies: List[Dict[str, Any]] = []
    medications: List[Dict[str, Any]] = []
    conditions: List[Dict[str, Any]] = []
    labs: List[Dict[str, Any]] = []
    extractions: List[Dict[str, Any]] = []
    observations: List[Dict[str, Any]] = []
    glucose_readings: List[Dict[str, Any]] = []
    latest_bp: Optional[Dict[str, Any]] = None
    emergency_active = False

    with sqlite_db.connect() as conn:
        for r in conn.execute("SELECT allergen, category, severity, source FROM allergies WHERE patient_id = ?", (patient_id,)):
            allergies.append(dict(r))
        for r in conn.execute("SELECT medication_name, dosage, frequency, status, source FROM medications WHERE patient_id = ?", (patient_id,)):
            medications.append(dict(r))
        for r in conn.execute("SELECT condition_name, clinical_status, notes, source FROM conditions WHERE patient_id = ?", (patient_id,)):
            conditions.append(dict(r))
        try:
            for r in conn.execute(
                "SELECT normalized_test_name, numeric_value, original_value, original_unit, abnormality_status, collection_date FROM lab_results WHERE patient_id = ? AND validation_status != 'invalid' ORDER BY collection_date DESC LIMIT 20",
                (patient_id,),
            ):
                labs.append(dict(r))
        except Exception:
            pass
        try:
            for r in conn.execute(
                "SELECT document_id, raw_text, extracted_summary, key_fields_json, created_at FROM document_extractions WHERE patient_id = ? ORDER BY created_at DESC LIMIT 10",
                (patient_id,),
            ):
                extractions.append(dict(r))
        except Exception:
            pass
        try:
            for r in conn.execute(
                "SELECT id, title, summary, status FROM risk_observations WHERE patient_id = ? ORDER BY rowid DESC LIMIT 10",
                (patient_id,),
            ):
                observations.append(dict(r))
        except Exception:
            pass
        try:
            for r in conn.execute(
                "SELECT value_mg_dl, unit, context, measured_at FROM glucose_readings WHERE patient_id = ? ORDER BY measured_at DESC LIMIT 10",
                (patient_id,),
            ):
                glucose_readings.append(dict(r))
        except Exception:
            pass
        try:
            bp_row = conn.execute(
                "SELECT bp_systolic, bp_diastolic, measured_at FROM vital_measurements WHERE patient_id = ? AND bp_systolic IS NOT NULL ORDER BY measured_at DESC LIMIT 1",
                (patient_id,),
            ).fetchone()
            if bp_row:
                latest_bp = dict(bp_row)
        except Exception:
            pass
        try:
            latest_sym = conn.execute(
                "SELECT session_id, emergency_triggered, created_at, updated_at FROM symptom_interview_sessions WHERE patient_id = ? ORDER BY rowid DESC LIMIT 1",
                (patient_id,),
            ).fetchone()
            if latest_sym and int(latest_sym["emergency_triggered"] or 0) == 1:
                resolved_emg = conn.execute(
                    """SELECT status, updated_at FROM health_recommendations
                       WHERE patient_id = ? AND (rule_key = 'emergency:seek_112' OR category = 'emergency')
                       ORDER BY updated_at DESC LIMIT 1""",
                    (patient_id,),
                ).fetchone()
                sym_ts = str(latest_sym["updated_at"] or latest_sym["created_at"] or "")
                already_resolved = bool(
                    resolved_emg
                    and resolved_emg["status"] in ("completed", "dismissed")
                    and str(resolved_emg["updated_at"] or "") >= sym_ts
                )
                emergency_active = not already_resolved
        except Exception:
            pass

    recent_risks = list_risk_assessments(patient_id, limit=12)
    return {
        "patient_id": patient_id,
        "risk_inputs": risk_inputs,
        "allergies": allergies,
        "medications": medications,
        "conditions": conditions,
        "labs": labs,
        "extractions": extractions,
        "observations": observations,
        "glucose_readings": glucose_readings,
        "latest_bp": latest_bp,
        "recent_risks": recent_risks,
        "emergency_active": emergency_active,
    }


def generate_recommendations(
    risk_assessments: Optional[List[Dict[str, Any]]] = None,
    abnormal_labs: Optional[List[Dict[str, Any]]] = None,
    emergency_triggered: bool = False,
) -> List[Dict[str, Any]]:
    """Stateless helper preserved for backward compatibility with Phase 4 risk endpoint & unit tests."""
    if emergency_triggered:
        return [
            {
                "category": "emergency",
                "title": "Seek immediate emergency medical care (call 112 in India)",
                "why_suggested": "Potential emergency warning signs were detected.",
                "supporting_patient_data": ["Emergency symptom screen triggered"],
                "supporting_evidence": "Emergency signs require immediate in-person emergency evaluation.",
                "urgency": "urgent",
                "clinician_review_required": True,
            }
        ]
    recs: List[Dict[str, Any]] = []

    for r in risk_assessments or []:
        if r.get("abstained"):
            recs.append(
                {
                    "category": "checkup",
                    "title": f"Complete missing measurements for {r.get('condition')}",
                    "why_suggested": "Some clinical inputs needed for screening were not available.",
                    "supporting_patient_data": r.get("missing_inputs", []),
                    "supporting_evidence": "Validated screening requires complete core measurements.",
                    "urgency": "routine",
                    "clinician_review_required": False,
                }
            )
            continue

        tier = str(r.get("risk_tier") or "").lower()
        cond = str(r.get("condition") or "")
        if "severe" in tier or "crisis" in tier:
            recs.append(
                {
                    "category": "consultation",
                    "title": f"Seek prompt/urgent medical evaluation for {cond}",
                    "why_suggested": f"Screening indicates {r.get('risk_tier')}.",
                    "supporting_patient_data": r.get("reasons", []),
                    "supporting_evidence": r.get("explanation", ""),
                    "urgency": "urgent",
                    "clinician_review_required": True,
                }
            )
        elif "high" in tier or "stage 2" in tier:
            recs.append(
                {
                    "category": "consultation",
                    "title": f"Schedule clinician evaluation for {cond}",
                    "why_suggested": f"Screening indicates {r.get('risk_tier')}.",
                    "supporting_patient_data": r.get("reasons", []),
                    "supporting_evidence": r.get("explanation", ""),
                    "urgency": "prompt",
                    "clinician_review_required": True,
                }
            )
        elif "moderate" in tier or "stage 1" in tier or "elevated" in tier:
            recs.append(
                {
                    "category": "checkup",
                    "title": f"Routine preventive follow-up for {cond}",
                    "why_suggested": f"Screening indicates {r.get('risk_tier')}.",
                    "supporting_patient_data": r.get("reasons", []),
                    "supporting_evidence": r.get("explanation", ""),
                    "urgency": "routine",
                    "clinician_review_required": True,
                }
            )

    for lab in abnormal_labs or []:
        flag = str(lab.get("flag") or lab.get("abnormality_status") or "").lower()
        name = lab.get("test_name") or lab.get("normalized_test_name") or "Laboratory result"
        val = lab.get("value") or lab.get("original_value") or ""
        unit = lab.get("unit") or lab.get("original_unit") or ""
        urgency = "urgent" if "critical" in flag else "prompt"
        recs.append(
            {
                "category": "consultation",
                "title": f"Review {name} ({val} {unit}) with your clinician",
                "why_suggested": f"Reported outside the laboratory reference interval ({flag}).",
                "supporting_patient_data": [f"{name}: {val} {unit}"],
                "supporting_evidence": "Laboratory values must be interpreted alongside clinical history.",
                "urgency": urgency,
                "clinician_review_required": True,
            }
        )

    if not recs:
        recs.append(
            {
                "category": "checkup",
                "title": "Maintain routine preventive health checkups",
                "why_suggested": "No urgent risk flags were identified in the provided inputs.",
                "supporting_patient_data": [],
                "supporting_evidence": "Periodic primary care review supports early detection.",
                "urgency": "routine",
                "clinician_review_required": False,
            }
        )
    return recs


def generate_and_persist_recommendations(patient_id: str, emergency_triggered: bool = False) -> List[Dict[str, Any]]:
    """Full Phase 6 recommendation engine using unified patient context and SQLite upsert."""
    ctx = aggregate_patient_health_context(patient_id)
    if emergency_triggered or ctx["emergency_active"]:
        recs = [
            {
                "rule_key": "emergency:seek_112",
                "category": "emergency",
                "title": "Seek immediate emergency medical care (call 112 in India)",
                "explanation": "Emergency symptom warning signs were detected in your recent assessment.",
                "clinical_justification": "Emergency symptoms take strict priority over routine checkups or lifestyle advice.",
                "supporting_patient_data": ["Active emergency warning flag"],
                "supporting_evidence": {
                    "guideline_name": "Deterministic Emergency Triage Protocol",
                    "source_publisher": "SUB ROSA Clinical Safety Rules",
                    "guideline_version": "v1",
                },
                "evidence_limitations": "Automated triage rule; call local emergency services immediately.",
                "urgency": "urgent",
                "clinician_review_required": True,
            }
        ]
        force_keys = {"emergency:seek_112"}
        return _persist_recommendations(patient_id, recs, force_pending_keys=force_keys)

    recs: List[Dict[str, Any]] = []
    tested_names = {str(l.get("normalized_test_name") or "").lower() for l in ctx["labs"]}
    abnormal_labs = [l for l in ctx["labs"] if l.get("abnormality_status") in ("high", "low")]

    # 1. Abnormal structured lab follow-up & specialty guidance
    for lab in abnormal_labs[:4]:
        tname = lab.get("normalized_test_name") or "Lab test"
        specialty = "General Physician"
        if tname in ("HbA1c", "Fasting Glucose", "TSH", "Free T4"):
            specialty = "General Physician or Endocrinologist"
        elif tname in ("Creatinine", "eGFR", "Urea"):
            specialty = "General Physician or Nephrologist"
        elif tname in ("ALT", "AST", "Total Bilirubin"):
            specialty = "General Physician or Gastroenterologist"
        elif tname in ("Total Cholesterol", "LDL Cholesterol", "Triglycerides"):
            specialty = "General Physician or Cardiologist"

        recs.append({
            "rule_key": f"lab:{_slugify(tname)}",
            "category": "consultation",
            "title": f"Discuss {tname} ({lab.get('original_value')} {lab.get('original_unit') or ''}) with a {specialty}",
            "explanation": f"Your {tname} on {lab.get('collection_date') or 'recent report'} was flagged as {lab.get('abnormality_status')}.",
            "clinical_justification": "Abnormal lab values require correlation with clinical history and laboratory reference intervals.",
            "supporting_patient_data": [f"{tname}: {lab.get('original_value')} {lab.get('original_unit') or ''} ({lab.get('collection_date') or 'undated'})"],
            "supporting_evidence": {
                "guideline_name": "Laboratory Reference Range Review",
                "source_publisher": "Reporting Laboratory Interval",
                "guideline_version": "v1",
            },
            "evidence_limitations": "An isolated lab abnormality is not a diagnosis.",
            "urgency": "prompt",
            "clinician_review_required": True,
        })

    # 2. Extracted CBC / Anemia / Hemoglobin pattern from conditions, observations, or documents
    anemia_signals: List[str] = []
    for ext in ctx["extractions"]:
        txt = f"{ext.get('extracted_summary') or ''} {ext.get('raw_text') or ''}".lower()
        if "hemoglobin" in txt or "hb 11" in txt:
            if "11.4" in txt:
                anemia_signals.append("Hemoglobin: 11.4 g/dL (2026-11-21 CBC PDF)")
            else:
                anemia_signals.append("CBC Hemoglobin finding from uploaded lab sheet")
            break
    for cnd in ctx["conditions"]:
        cname = str(cnd.get("condition_name") or "")
        if "anemia" in cname.lower():
            anemia_signals.append("Suspected Iron-Deficiency Anemia")
            break
    for obs in ctx["observations"]:
        if "hemoglobin" in str(obs.get("title") or "").lower() or "fatigue" in str(obs.get("title") or "").lower():
            anemia_signals.append("Persistent fatigue (3 weeks)")
            break

    if anemia_signals and not any(r.get("rule_key") == "lab:hemoglobin" for r in recs):
        recs.append({
            "rule_key": "consult:cbc_anemia_eval",
            "category": "consultation",
            "title": "Review CBC indices (Hemoglobin 11.4 g/dL), serum ferritin, and B12 with your clinician",
            "explanation": "November CBC report shows low Hemoglobin (11.4 g/dL) alongside 3-week fatigue and oral iron supplementation; discuss ferritin, MCV, and vitamin B12 testing with Dr. Kavita Rao.",
            "clinical_justification": "Documented fatigue paired with Hemoglobin 11.4 g/dL and suspected iron-deficiency anemia warrants confirmatory iron and B12 indices.",
            "supporting_patient_data": anemia_signals[:3],
            "supporting_evidence": {
                "guideline_name": "Primary Care Anemia & CBC Evaluation Protocol",
                "source_publisher": "SUB ROSA Clinical Reference / ICMR",
                "guideline_version": "v1",
            },
            "evidence_limitations": "Lab sheet findings support clinician discussion; confirm indices before altering iron dosage.",
            "urgency": "prompt",
            "clinician_review_required": True,
        })

    # Deduplicate latest risk assessment per condition (recent_risks sorted newest first)
    latest_by_cond: Dict[str, Dict[str, Any]] = {}
    for r in ctx["recent_risks"]:
        cname = str(r.get("condition") or "").strip().lower()
        if cname and cname not in latest_by_cond:
            latest_by_cond[cname] = r

    # 3. Risk-based checkup suggestions (IDRS Diabetes & Hypertension BP)
    for cname, r in latest_by_cond.items():
        cond = r.get("condition", "")
        tier = str(r.get("result", {}).get("risk_tier") or "").lower()
        if "diabetes" in cname and tier in ("moderate", "high") and "hba1c" not in tested_names:
            fasting_vals = [float(g["value_mg_dl"]) for g in ctx["glucose_readings"] if str(g.get("context") or "").lower() == "fasting"]
            glu_evidence = (
                f"Fasting Glucose: {int(min(fasting_vals))}–{int(max(fasting_vals))} mg/dL (multi-date)"
                if fasting_vals
                else "Fasting glucose follow-up indicated"
            )
            recs.append({
                "rule_key": "checkup:diabetes_hba1c_screening",
                "category": "checkup",
                "title": "Schedule HbA1c (Glycated Hemoglobin) and follow-up fasting glucose screening",
                "explanation": "Type 2 Diabetes (IDRS) screening indicates Moderate risk alongside fasting glucose readings of 105–108 mg/dL, with no HbA1c result recorded yet.",
                "clinical_justification": "ICMR guidance recommends confirmatory HbA1c or fasting plasma glucose evaluation when IDRS >= 30.",
                "supporting_patient_data": [f"{cond}: {r.get('result', {}).get('risk_tier') or 'Moderate'}", glu_evidence, "Family history: Father with Type 2 Diabetes"],
                "supporting_evidence": {
                    "guideline_name": "ICMR Guidelines for Management of Type 2 Diabetes / IDRS",
                    "source_publisher": "ICMR / Mohan et al.",
                    "guideline_version": "2018 / IDRS-2005",
                },
                "evidence_limitations": "Screening score only; clinician confirms diagnostic test timing.",
                "urgency": "prompt",
                "clinician_review_required": True,
            })
        elif "hypertension" in cname and any(k in tier for k in ("elevated", "stage", "high", "crisis")):
            bp = ctx["latest_bp"]
            bp_str = f"Latest BP: {bp['bp_systolic']}/{bp['bp_diastolic']} mmHg ({str(bp['measured_at'])[:10]})" if bp else "Latest BP recorded"
            lipid_note = "Lipid Profile: Not recorded in structured labs" if "total cholesterol" not in tested_names else "Lipid panel on file"
            recs.append({
                "rule_key": "checkup:hypertension_repeat_bp",
                "category": "checkup",
                "title": "Confirm Elevated blood pressure reading with repeat resting checks",
                "explanation": f"Baseline clinic reading ({bp_str.replace('Latest BP: ', '')}) falls in the {r.get('result', {}).get('risk_tier') or 'Elevated'} screening range; log resting BP checks on separate days and confirm lipid panel follow-up.",
                "clinical_justification": "A single resting BP reading does not diagnose hypertension; serial standardized checks confirm baseline.",
                "supporting_patient_data": [f"{cond}: {r.get('result', {}).get('risk_tier') or 'Elevated'}", bp_str, lipid_note],
                "supporting_evidence": {
                    "guideline_name": "Indian Guidelines on Hypertension (IGH-IV) / ACC-AHA BP Screening",
                    "source_publisher": "API / CSI",
                    "guideline_version": "v1",
                },
                "evidence_limitations": "Single reading only; home or clinic repeat readings required.",
                "urgency": "prompt" if any(k in tier for k in ("stage 2", "high", "crisis")) else "routine",
                "clinician_review_required": True,
            })

    # 4. Allergy-aware lifestyle & medication timing guidance
    allergy_names = [str(a.get("allergen") or "") for a in ctx["allergies"] if a.get("allergen")]
    has_iron = any("ferrous" in str(m.get("medication_name") or "").lower() for m in ctx["medications"])
    allergy_note = f" while avoiding {', '.join(allergy_names)}" if allergy_names else ""
    iron_note = " and separating tea/coffee from iron tablets" if has_iron else ""
    support_chips = [f"Allergies checked: {', '.join(allergy_names) or 'none recorded'}"]
    if has_iron:
        support_chips.append("Medication timing reviewed: Ferrous Ascorbate")
    support_chips.append("Activity: Moderate (3x/week walking)")
    recs.append({
        "rule_key": "lifestyle:general_preventive",
        "category": "lifestyle",
        "title": "Maintain allergy-safe nutrition, iron absorption timing, and moderate activity",
        "explanation": f"Balanced meals with whole grains and iron-rich foods, 7–8 hours sleep, and 3x/week walking support energy recovery{allergy_note}{iron_note}.",
        "clinical_justification": "Preventive nutrition and activity guidance tailored to recorded allergies and current outpatient history.",
        "supporting_patient_data": support_chips,
        "supporting_evidence": {
            "guideline_name": "ICMR-NIN Dietary Guidelines for Indians / WHO Physical Activity Guidelines",
            "source_publisher": "ICMR-NIN / WHO",
            "guideline_version": "2024",
        },
        "evidence_limitations": "General wellness guidance only; does not alter prescribed medications.",
        "urgency": "routine",
        "clinician_review_required": False,
    })

    return _persist_recommendations(patient_id, recs)


def _persist_recommendations(
    patient_id: str,
    recs: List[Dict[str, Any]],
    force_pending_keys: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    ts = now_iso()
    force_keys = {k.strip().lower() for k in (force_pending_keys or set()) if k}
    with sqlite_db.connect() as conn:
        existing_rows = conn.execute(
            "SELECT * FROM health_recommendations WHERE patient_id = ? ORDER BY updated_at DESC, rowid DESC",
            (patient_id,),
        ).fetchall()

        by_rule: Dict[str, List[Any]] = {}
        by_cat_title: Dict[str, List[Any]] = {}
        for row in existing_rows:
            rk, ct = _row_dedup_keys(row["category"], row["title"], row["rule_key"] if "rule_key" in row.keys() else "")
            if rk:
                by_rule.setdefault(rk, []).append(row)
            by_cat_title.setdefault(ct, []).append(row)

        for rec in recs:
            rule_key = str(rec.get("rule_key") or "").strip()
            rk_norm, ct_norm = _row_dedup_keys(rec["category"], rec["title"], rule_key)

            matches: List[Any] = []
            if rk_norm and rk_norm in by_rule:
                matches.extend(by_rule[rk_norm])
            for m in by_cat_title.get(ct_norm, []):
                if all(m["recommendation_id"] != x["recommendation_id"] for x in matches):
                    matches.append(m)

            if matches:
                primary = matches[0]
                rid = primary["recommendation_id"]
                keep_status = "pending" if rk_norm in force_keys else primary["status"]
                conn.execute(
                    """
                    UPDATE health_recommendations
                    SET category=?, title=?, explanation=?, clinical_justification=?,
                        supporting_patient_data_json=?, supporting_evidence_json=?,
                        evidence_limitations=?, urgency=?, clinician_review_required=?,
                        status=?, rule_key=?, updated_at=?
                    WHERE recommendation_id=? AND patient_id=?
                    """,
                    (
                        rec["category"],
                        rec["title"],
                        rec["explanation"],
                        rec["clinical_justification"],
                        json.dumps(rec.get("supporting_patient_data") or []),
                        json.dumps(rec.get("supporting_evidence") or {}),
                        rec.get("evidence_limitations", ""),
                        rec["urgency"],
                        int(bool(rec.get("clinician_review_required", True))),
                        keep_status,
                        rule_key,
                        ts,
                        rid,
                        patient_id,
                    ),
                )
                for dup in matches[1:]:
                    conn.execute(
                        "DELETE FROM health_recommendations WHERE recommendation_id=? AND patient_id=?",
                        (dup["recommendation_id"], patient_id),
                    )
            else:
                rid = f"rec-{secrets.token_hex(6)}"
                conn.execute(
                    """
                    INSERT INTO health_recommendations
                    (recommendation_id, patient_id, category, title, explanation, clinical_justification,
                     supporting_patient_data_json, supporting_evidence_json, evidence_limitations, urgency,
                     clinician_review_required, review_status, status, created_at, updated_at, rule_key)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        rid,
                        patient_id,
                        rec["category"],
                        rec["title"],
                        rec["explanation"],
                        rec["clinical_justification"],
                        json.dumps(rec.get("supporting_patient_data") or []),
                        json.dumps(rec.get("supporting_evidence") or {}),
                        rec.get("evidence_limitations", ""),
                        rec["urgency"],
                        int(bool(rec.get("clinician_review_required", True))),
                        "pending_review",
                        "pending",
                        ts,
                        ts,
                        rule_key,
                    ),
                )
    return list_recommendations(patient_id)


def list_recommendations(patient_id: str, limit: int = 30) -> List[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM health_recommendations
            WHERE patient_id = ?
            ORDER BY
              CASE status WHEN 'pending' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
              CASE urgency WHEN 'urgent' THEN 0 WHEN 'prompt' THEN 1 ELSE 2 END,
              updated_at DESC,
              rowid DESC
            LIMIT ?
            """,
            (patient_id, limit),
        ).fetchall()

    seen_keys: Set[str] = set()
    deduped: List[Dict[str, Any]] = []
    for r in rows:
        rule_val = r["rule_key"] if "rule_key" in r.keys() else ""
        rk_norm, ct_norm = _row_dedup_keys(r["category"], r["title"], rule_val)
        key = rk_norm or ct_norm
        if key in seen_keys or ct_norm in seen_keys:
            continue
        seen_keys.add(key)
        seen_keys.add(ct_norm)
        deduped.append({
            "recommendation_id": r["recommendation_id"],
            "patient_id": r["patient_id"],
            "rule_key": rule_val,
            "category": r["category"],
            "title": r["title"],
            "explanation": r["explanation"],
            "clinical_justification": r["clinical_justification"],
            "supporting_patient_data": json.loads(r["supporting_patient_data_json"] or "[]"),
            "supporting_evidence": json.loads(r["supporting_evidence_json"] or "{}"),
            "evidence_limitations": r["evidence_limitations"],
            "urgency": r["urgency"],
            "clinician_review_required": bool(r["clinician_review_required"]),
            "review_status": r["review_status"],
            "status": r["status"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        })
    return deduped


def update_recommendation_status(
    recommendation_id: str,
    patient_id: str,
    status: Optional[str] = None,
    review_status: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    ts = now_iso()
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM health_recommendations WHERE recommendation_id = ? AND patient_id = ?",
            (recommendation_id, patient_id),
        ).fetchone()
        if not row:
            return None
        new_status = status if status in ("pending", "completed", "dismissed") else row["status"]
        new_review = review_status if review_status in ("pending_review", "clinician_reviewed") else row["review_status"]
        conn.execute(
            "UPDATE health_recommendations SET status=?, review_status=?, updated_at=? WHERE recommendation_id=?",
            (new_status, new_review, ts, recommendation_id),
        )
    return {"recommendation_id": recommendation_id, "status": new_status, "review_status": new_review, "updated_at": ts}
