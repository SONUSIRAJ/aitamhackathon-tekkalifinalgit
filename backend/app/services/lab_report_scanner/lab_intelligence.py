"""
Laboratory Intelligence Metadata, LOINC Mapping, Critical Panic Rules & Trend Analysis.

Never invents reference ranges or trends across incompatible units.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

LAB_METADATA: Dict[str, Dict[str, Any]] = {
    "Hemoglobin": {
        "loinc": "718-7",
        "category": "CBC",
        "what_it_measures": "Oxygen-carrying protein in red blood cells.",
        "why_performed": "Screens for anaemia, blood loss, or polycythaemia.",
        "critical_low": 7.0,
        "critical_high": 20.0,
    },
    "Platelet Count": {
        "loinc": "777-3",
        "category": "CBC",
        "what_it_measures": "Cell fragments that help blood clot.",
        "why_performed": "Evaluates bleeding or clotting risk.",
        "critical_low": 20.0,
        "critical_high": 1000.0,
    },
    "WBC Count": {
        "loinc": "6690-2",
        "category": "CBC",
        "what_it_measures": "Total white blood cells fighting infection.",
        "why_performed": "Checks for infection, inflammation, or bone marrow conditions.",
        "critical_low": 1.0,
        "critical_high": 50.0,
    },
    "RDW": {
        "loinc": "788-0",
        "category": "CBC",
        "what_it_measures": "Variation in red blood cell size.",
        "why_performed": "Helps classify types of anaemia alongside MCV.",
    },
    "Fasting Glucose": {
        "loinc": "1558-6",
        "category": "Diabetes",
        "what_it_measures": "Blood sugar after at least 8 hours of fasting.",
        "why_performed": "Screens for and monitors diabetes or hypoglycaemia.",
        "critical_low": 45.0,
        "critical_high": 450.0,
    },
    "Random Glucose": {
        "loinc": "2345-7",
        "category": "Diabetes",
        "what_it_measures": "Blood sugar at any time of day regardless of meals.",
        "why_performed": "Checks acute high or low blood sugar.",
        "critical_low": 45.0,
        "critical_high": 450.0,
    },
    "HbA1c": {
        "loinc": "4548-4",
        "category": "Diabetes",
        "what_it_measures": "Average blood glucose over the past 2–3 months.",
        "why_performed": "Diagnoses and monitors long-term glycaemic control.",
    },
    "Creatinine": {
        "loinc": "2160-0",
        "category": "KFT",
        "what_it_measures": "Muscle waste product filtered by the kidneys.",
        "why_performed": "Evaluates kidney filtration function.",
        "critical_high": 5.0,
    },
    "eGFR": {
        "loinc": "33914-3",
        "category": "KFT",
        "what_it_measures": "Estimated glomerular filtration rate of the kidneys.",
        "why_performed": "Stages kidney function.",
        "critical_low": 15.0,
    },
    "Potassium": {
        "loinc": "2823-3",
        "category": "Electrolytes",
        "what_it_measures": "Blood potassium critical for heart rhythm and nerve/muscle function.",
        "why_performed": "Monitors electrolyte balance and kidney/medication effects.",
        "critical_low": 2.5,
        "critical_high": 6.5,
    },
    "Sodium": {
        "loinc": "2951-2",
        "category": "Electrolytes",
        "what_it_measures": "Blood sodium regulating fluid balance.",
        "why_performed": "Evaluates dehydration, kidney, or endocrine issues.",
        "critical_low": 120.0,
        "critical_high": 160.0,
    },
    "ALT": {
        "loinc": "1742-6",
        "category": "LFT",
        "what_it_measures": "Liver enzyme released when liver cells are stressed.",
        "why_performed": "Screens for liver inflammation or injury.",
    },
    "AST": {
        "loinc": "1920-8",
        "category": "LFT",
        "what_it_measures": "Enzyme found in liver, heart, and muscle.",
        "why_performed": "Evaluates liver or muscle injury.",
    },
    "TSH": {
        "loinc": "3016-3",
        "category": "Thyroid",
        "what_it_measures": "Pituitary hormone regulating the thyroid gland.",
        "why_performed": "Primary screen for hypothyroidism or hyperthyroidism.",
    },
    "Total Cholesterol": {
        "loinc": "2093-3",
        "category": "Lipid",
        "what_it_measures": "Total cholesterol in blood (HDL + LDL + VLDL).",
        "why_performed": "Assesses cardiovascular lipid risk.",
    },
    "LDL Cholesterol": {
        "loinc": "13457-7",
        "category": "Lipid",
        "what_it_measures": "Low-density lipoprotein cholesterol.",
        "why_performed": "Guides cardiovascular risk management.",
    },
}


def check_critical_value(test_name: str, numeric_value: Optional[float], unit: Optional[str] = None) -> Optional[str]:
    if numeric_value is None:
        return None
    converted = convert_lab_unit(test_name, numeric_value, unit)
    val = converted["canonical_value"] if converted["converted"] else numeric_value
    meta = LAB_METADATA.get(test_name) or {}
    crit_low = meta.get("critical_low")
    crit_high = meta.get("critical_high")
    if crit_low is not None and val <= crit_low:
        return "critical_low"
    if crit_high is not None and val >= crit_high:
        return "critical_high"
    return None


# Canonical units + deterministic SI <-> Conventional conversion rules
# Inspired by blood-panel-pipeline & reportwise rules-first normalization.
_CANONICAL_UNITS: Dict[str, str] = {
    "Fasting Glucose": "mg/dL",
    "Random Glucose": "mg/dL",
    "Post-prandial Glucose": "mg/dL",
    "HbA1c": "%",
    "Creatinine": "mg/dL",
    "Hemoglobin": "g/dL",
    "Total Cholesterol": "mg/dL",
    "HDL Cholesterol": "mg/dL",
    "LDL Cholesterol": "mg/dL",
    "Triglycerides": "mg/dL",
    "Total Bilirubin": "mg/dL",
    "Direct Bilirubin": "mg/dL",
    "Uric Acid": "mg/dL",
    "Calcium": "mg/dL",
    "Blood Urea Nitrogen": "mg/dL",
}


def normalize_unit_label(unit: Optional[str]) -> str:
    u = str(unit or "").strip()
    if not u:
        return ""
    low = u.lower().replace("µ", "u").replace("μ", "u").replace(" ", "")
    aliases = {
        "mg/dl": "mg/dL",
        "mg%": "mg/dL",
        "mmol/l": "mmol/L",
        "umol/l": "umol/L",
        "g/dl": "g/dL",
        "gm/dl": "g/dL",
        "g/l": "g/L",
        "%": "%",
        "mmol/mol": "mmol/mol",
        "u/l": "U/L",
        "iu/l": "IU/L",
        "miu/l": "mIU/L",
        "uiu/ml": "uIU/mL",
        "meq/l": "mEq/L",
        "10^3/ul": "10^3/uL",
        "10^6/ul": "10^6/uL",
        "k/ul": "10^3/uL",
    }
    return aliases.get(low, u)


def convert_lab_unit(test_name: str, value: Optional[float], unit: Optional[str]) -> Dict[str, Any]:
    """Deterministically convert compatible SI/Conventional lab units to canonical unit.
    Always preserves original_value and original_unit."""
    norm_u = normalize_unit_label(unit)
    canon_u = _CANONICAL_UNITS.get(test_name, norm_u)
    if value is None or not norm_u or norm_u == canon_u:
        return {
            "original_value": value,
            "original_unit": unit or "",
            "canonical_value": value,
            "canonical_unit": canon_u or norm_u,
            "converted": False,
        }

    v = float(value)
    converted_val: Optional[float] = None
    if test_name in ("Fasting Glucose", "Random Glucose", "Post-prandial Glucose") and norm_u == "mmol/L":
        converted_val = round(v * 18.0182, 2)
    elif test_name == "HbA1c" and norm_u == "mmol/mol":
        converted_val = round((v / 10.929) + 2.15, 2)
    elif test_name == "Creatinine" and norm_u == "umol/L":
        converted_val = round(v / 88.4, 3)
    elif test_name in ("Total Cholesterol", "HDL Cholesterol", "LDL Cholesterol") and norm_u == "mmol/L":
        converted_val = round(v * 38.67, 1)
    elif test_name == "Triglycerides" and norm_u == "mmol/L":
        converted_val = round(v * 88.57, 1)
    elif test_name == "Hemoglobin":
        if norm_u == "g/L":
            converted_val = round(v / 10.0, 2)
        elif norm_u == "mmol/L":
            converted_val = round(v * 1.6114, 2)
    elif test_name in ("Total Bilirubin", "Direct Bilirubin") and norm_u == "umol/L":
        converted_val = round(v / 17.104, 2)
    elif test_name == "Uric Acid" and norm_u == "umol/L":
        converted_val = round(v / 59.48, 2)
    elif test_name == "Calcium" and norm_u == "mmol/L":
        converted_val = round(v * 4.008, 2)
    elif test_name == "Blood Urea Nitrogen" and norm_u == "mmol/L":
        converted_val = round(v * 2.801, 2)

    if converted_val is not None:
        return {
            "original_value": value,
            "original_unit": unit or "",
            "canonical_value": converted_val,
            "canonical_unit": canon_u,
            "converted": True,
        }
    return {
        "original_value": value,
        "original_unit": unit or "",
        "canonical_value": value,
        "canonical_unit": norm_u,
        "converted": False,
    }


def analyze_lab_history(
    test_name: str,
    history_rows: List[Dict[str, Any]],
    convert_units: bool = False,
) -> Dict[str, Any]:
    """
    Compare chronological lab results for a single test.
    When convert_units=True, applies deterministic SI <-> Conventional unit normalization
    while preserving original values/units and refusing genuinely incompatible units.
    """
    meta = LAB_METADATA.get(test_name, {})
    normalized_points: List[Dict[str, Any]] = []
    canonical_units = set()
    conversions_applied = 0

    for r in history_rows:
        raw_val = r.get("numeric_value")
        raw_unit = r.get("original_unit")
        if convert_units:
            conv = convert_lab_unit(test_name, raw_val, raw_unit)
            if conv["canonical_unit"]:
                canonical_units.add(conv["canonical_unit"].lower())
            if conv["converted"]:
                conversions_applied += 1
            normalized_points.append({**r, **conv})
        else:
            u_str = str(raw_unit or "").strip()
            if u_str:
                canonical_units.add(u_str.lower())
            normalized_points.append({
                **r,
                "original_value": raw_val,
                "original_unit": u_str,
                "canonical_value": raw_val,
                "canonical_unit": u_str,
                "converted": False,
            })

    numeric_points = [r for r in normalized_points if r.get("canonical_value") is not None]
    latest = normalized_points[-1] if normalized_points else None
    crit_flag = check_critical_value(
        test_name,
        latest.get("original_value") if latest else None,
        latest.get("original_unit") if latest else None,
    )

    if len(canonical_units) > 1:
        return {
            "test_name": test_name,
            "loinc": meta.get("loinc", ""),
            "category": meta.get("category", "General"),
            "what_it_measures": meta.get("what_it_measures", ""),
            "why_performed": meta.get("why_performed", ""),
            "trend_direction": "incompatible_units",
            "delta": None,
            "unit_warning": f"Multiple incompatible units found ({', '.join(sorted(canonical_units))}); trend not computed.",
            "critical_flag": crit_flag,
            "clinician_review_recommended": True,
            "provenance": "deterministic_rule",
        }

    if len(numeric_points) < 2:
        return {
            "test_name": test_name,
            "loinc": meta.get("loinc", ""),
            "category": meta.get("category", "General"),
            "what_it_measures": meta.get("what_it_measures", ""),
            "why_performed": meta.get("why_performed", ""),
            "trend_direction": "insufficient_data",
            "delta": None,
            "point_count": len(numeric_points),
            "critical_flag": crit_flag,
            "clinician_review_recommended": bool(crit_flag or (latest and latest.get("is_abnormal"))),
            "provenance": "deterministic_rule",
        }

    first_val = float(numeric_points[0]["canonical_value"])
    last_val = float(numeric_points[-1]["canonical_value"])
    delta = round(last_val - first_val, 3)
    percent_change = round((delta / abs(first_val)) * 100.0, 1) if first_val else None
    rel = abs(delta) / (abs(first_val) or 1.0)
    if rel < 0.03:
        direction = "stable"
    elif delta > 0:
        direction = "rising"
    else:
        direction = "falling"

    canon_unit_display = numeric_points[-1].get("canonical_unit") or ""
    return {
        "test_name": test_name,
        "loinc": meta.get("loinc", ""),
        "category": meta.get("category", "General"),
        "what_it_measures": meta.get("what_it_measures", ""),
        "why_performed": meta.get("why_performed", ""),
        "trend_direction": direction,
        "delta": delta,
        "percent_change": percent_change,
        "first_value": first_val,
        "latest_value": last_val,
        "point_count": len(numeric_points),
        "unit": canon_unit_display,
        "unit_conversions_applied": conversions_applied,
        "critical_flag": crit_flag,
        "clinician_review_recommended": bool(crit_flag or (latest and latest.get("is_abnormal")) or direction != "stable"),
        "provenance": "deterministic_rule",
        "guidance": (
            "Critical value detected — seek prompt clinician evaluation."
            if crit_flag
            else f"Observed {direction} trend (change {delta:+} {canon_unit_display}). Discuss historical changes with your clinician."
        ),
    }


def summarize_lab_panel(results: List[Dict[str, Any]], include_rag: bool = False) -> Dict[str, Any]:
    """Group lab results by panel, preserve units/ranges, flag abnormal/critical values,
    and optionally attach Qdrant Medical RAG citations for abnormal findings."""
    panels: Dict[str, List[Dict[str, Any]]] = {}
    abnormal_items: List[Dict[str, Any]] = []
    critical_items: List[Dict[str, Any]] = []

    for row in results:
        name = str(row.get("standardized_test_name") or row.get("raw_test_name") or "Unknown Test")
        meta = LAB_METADATA.get(name, {})
        category = meta.get("category", "General")
        num_val = row.get("numeric_value")
        unit = row.get("original_unit")
        conv = convert_lab_unit(name, num_val, unit)
        crit = check_critical_value(name, num_val, unit)
        is_abn = bool(row.get("is_abnormal")) or (row.get("abnormality_status") not in (None, "", "normal", "unknown"))
        enriched = {
            "test_name": name,
            "loinc": meta.get("loinc", ""),
            "category": category,
            "original_value": row.get("original_value") if row.get("original_value") is not None else num_val,
            "original_unit": unit or "",
            "canonical_value": conv["canonical_value"],
            "canonical_unit": conv["canonical_unit"],
            "converted": conv["converted"],
            "reference_low": row.get("reference_low"),
            "reference_high": row.get("reference_high"),
            "abnormality_status": row.get("abnormality_status") or ("abnormal" if is_abn else "unknown"),
            "critical_flag": crit,
            "report_date": row.get("report_date") or row.get("created_at") or "",
            "source": row.get("source") or "lab_report_extraction",
            "confidence": row.get("ocr_confidence") if row.get("ocr_confidence") is not None else row.get("confidence"),
            "what_it_measures": meta.get("what_it_measures", ""),
        }
        panels.setdefault(category, []).append(enriched)
        if crit:
            critical_items.append(enriched)
        if is_abn or crit:
            abnormal_items.append(enriched)

    rag_citations: List[Dict[str, Any]] = []
    if include_rag and abnormal_items:
        try:
            from app.services.rag import medical_knowledge_rag
            query_terms = ", ".join(item["test_name"] for item in abnormal_items[:4])
            rag_citations = medical_knowledge_rag.search(f"abnormal laboratory result {query_terms}", limit=3)
        except Exception:
            rag_citations = []

    return {
        "total_results": len(results),
        "abnormal_count": len(abnormal_items),
        "critical_count": len(critical_items),
        "panels": panels,
        "abnormal_items": abnormal_items,
        "critical_items": critical_items,
        "rag_citations": rag_citations,
        "provenance": "deterministic_rule",
        "clinical_disclaimer": "Lab flags compare against provided reference ranges only. Discuss all abnormal or critical results with a qualified clinician.",
    }
