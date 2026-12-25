"""
Inochi AI-Powered Nutrition Companion Service.

Integrates:
  - Authorised patient medical reports, lab results, conditions, and allergies (SQLite)
  - Vegetarian / Non-Vegetarian preferences
  - Report-aware What to Eat / What to Limit recommendations
  - Dynamic Meal Plan Engine (daily & 7-day, variety-aware, allergy-safe)
  - Vision-capable AI Food Recognition (Ollama/Cloud vision when configured; honest fallback)
  - Qdrant RAG + AI Provider Manager (`ai_manager`) contextual Nutrition Chat
"""

from __future__ import annotations

import base64
import json
import logging
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.ai.provider_manager import ai_manager
from app.ai.providers.base import ChatMessage, ChatRequest, strip_thinking
from app.config import settings
from app.db.sqlite_db import UPLOAD_DIR, sqlite_db
from app.services.nutrition_service import (
    FOOD_CATALOG,
    calculate_food_nutrition,
    get_daily_food_log,
    get_food_by_id,
    get_food_diary_history,
    is_medication_allergy,
    is_non_veg_food,
    search_foods,
)

logger = logging.getLogger("subrosa.nutrition_ai")

NUTRITION_UPLOAD_DIR = UPLOAD_DIR / "nutrition"
NUTRITION_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _food_image_svg_data_uri(title: str, bg_hex: str = "#EAF4EE", accent_hex: str = "#173B45") -> str:
    """Deterministic lightweight SVG food thumbnail (works 100% offline with zero broken URLs)."""
    short = (title or "Food")[:18].replace("&", "&amp;").replace("<", "&lt;")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="140" viewBox="0 0 240 140">'
        f'<rect width="240" height="140" rx="12" fill="{bg_hex}"/>'
        f'<circle cx="120" cy="58" r="34" fill="#ffffff" stroke="{accent_hex}" stroke-width="2.5"/>'
        f'<circle cx="120" cy="58" r="22" fill="{bg_hex}"/>'
        f'<text x="120" y="116" text-anchor="middle" font-family="Inter,system-ui,sans-serif" font-size="13" font-weight="600" fill="{accent_hex}">{short}</text>'
        f'</svg>'
    )
    return "data:image/svg+xml;utf8," + svg.replace("#", "%23")


def get_nutrition_preferences(patient_id: str) -> Dict[str, Any]:
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM nutrition_preferences WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
    if row:
        return dict(row)
    return {
        "patient_id": patient_id,
        "diet_type": "veg",
        "region_pref": "indian",
        "notes": "",
        "updated_at": "",
    }


def set_nutrition_preferences(
    patient_id: str,
    diet_type: str,
    region_pref: str = "indian",
    notes: str = "",
) -> Dict[str, Any]:
    dt = "non_veg" if diet_type == "non_veg" else "veg"
    ts = _now_iso()
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO nutrition_preferences (patient_id, diet_type, region_pref, notes, updated_at)
               VALUES (?,?,?,?,?)
               ON CONFLICT(patient_id) DO UPDATE SET
                 diet_type = excluded.diet_type,
                 region_pref = excluded.region_pref,
                 notes = excluded.notes,
                 updated_at = excluded.updated_at""",
            (patient_id, dt, (region_pref or "indian")[:40], (notes or "")[:300], ts),
        )
        conn.commit()
    return {
        "patient_id": patient_id,
        "diet_type": dt,
        "region_pref": region_pref or "indian",
        "notes": notes or "",
        "updated_at": ts,
    }


def _get_patient_clinical_snapshot(patient_id: str) -> Dict[str, Any]:
    with sqlite_db.connect() as conn:
        profile_row = conn.execute(
            "SELECT * FROM patient_profiles WHERE patient_id = ?",
            (patient_id,),
        ).fetchone()
        allergies = [
            dict(r)
            for r in conn.execute("SELECT allergen, category, severity FROM allergies WHERE patient_id = ?", (patient_id,)).fetchall()
        ]
        conditions = [
            dict(r)
            for r in conn.execute("SELECT condition_name, clinical_status FROM conditions WHERE patient_id = ?", (patient_id,)).fetchall()
        ]
        labs = [
            dict(r)
            for r in conn.execute(
                """SELECT lr.id, lr.scan_id, lr.normalized_test_name, lr.original_test_name,
                          lr.original_value, lr.numeric_value, lr.original_unit,
                          lr.reference_low, lr.reference_high, lr.abnormality_status,
                          lr.is_abnormal, COALESCE(lr.collection_date, lrs.created_at, lr.created_at) AS report_date
                   FROM lab_results lr
                   LEFT JOIN lab_report_scans lrs ON lr.scan_id = lrs.id
                   WHERE lr.patient_id = ? AND lr.validation_status != 'invalid'
                   ORDER BY report_date DESC LIMIT 30""",
                (patient_id,),
            ).fetchall()
        ]
        vitals = [
            dict(r)
            for r in conn.execute(
                "SELECT bp_systolic, bp_diastolic, weight_kg, bmi, measured_at FROM vital_measurements WHERE patient_id = ? ORDER BY measured_at DESC LIMIT 5",
                (patient_id,),
            ).fetchall()
        ]
        glucose = [
            dict(r)
            for r in conn.execute(
                "SELECT value_mg_dl, unit, context, measured_at FROM glucose_readings WHERE patient_id = ? ORDER BY measured_at DESC LIMIT 8",
                (patient_id,),
            ).fetchall()
        ]
    return {
        "profile": dict(profile_row) if profile_row else {},
        "allergies": allergies,
        "conditions": conditions,
        "labs": labs,
        "vitals": vitals,
        "glucose": glucose,
    }


def get_patient_report_insights(patient_id: str) -> Dict[str, Any]:
    snap = _get_patient_clinical_snapshot(patient_id)
    labs = snap["labs"]
    seen_tests: set[str] = set()
    insights: List[Dict[str, Any]] = []

    for row in labs:
        tname = row.get("normalized_test_name") or row.get("original_test_name") or "Lab Test"
        if tname in seen_tests:
            continue
        seen_tests.add(tname)
        ref_low = row.get("reference_low")
        ref_high = row.get("reference_high")
        ref_str = f"{ref_low} – {ref_high}" if (ref_low is not None and ref_high is not None) else "Not provided"
        status = row.get("abnormality_status") or ("abnormal" if row.get("is_abnormal") else "normal")
        insights.append({
            "lab_result_id": row.get("id"),
            "scan_id": row.get("scan_id"),
            "test_name": tname,
            "value": row.get("original_value") if row.get("original_value") is not None else row.get("numeric_value"),
            "numeric_value": row.get("numeric_value"),
            "unit": row.get("original_unit") or "",
            "report_date": str(row.get("report_date") or "")[:10],
            "reference_range": ref_str,
            "status": status,
        })

    # Include latest glucose/BP readings only as supplementary vitals if no lab entries exist for them
    latest_glucose = snap["glucose"][0] if snap["glucose"] else None
    latest_vital = snap["vitals"][0] if snap["vitals"] else None
    food_allergies = [
        a["allergen"]
        for a in snap["allergies"]
        if a.get("allergen") and not is_medication_allergy(a.get("allergen", ""), a.get("category", ""))
    ]
    drug_allergies = [
        a["allergen"]
        for a in snap["allergies"]
        if a.get("allergen") and is_medication_allergy(a.get("allergen", ""), a.get("category", ""))
    ]
    return {
        "patient_id": patient_id,
        "connected": len(insights) > 0,
        "insight_count": len(insights),
        "insights": insights,
        "latest_glucose": latest_glucose,
        "latest_bp": (
            {
                "systolic": latest_vital.get("bp_systolic"),
                "diastolic": latest_vital.get("bp_diastolic"),
                "measured_at": str(latest_vital.get("measured_at") or "")[:10],
            }
            if latest_vital and latest_vital.get("bp_systolic") is not None
            else None
        ),
        "allergies": food_allergies,
        "food_allergies": food_allergies,
        "drug_allergies": drug_allergies,
        "conditions": [c["condition_name"] for c in snap["conditions"] if c.get("condition_name")],
    }


def _food_conflicts_with_allergies(food: Dict[str, Any], patient_allergies: List[str]) -> Optional[str]:
    food_allergens = [str(a).lower() for a in food.get("allergens", [])]
    for pa in patient_allergies:
        pa_l = pa.lower().strip()
        if not pa_l or is_medication_allergy(pa_l):
            continue
        for fa in food_allergens:
            if pa_l in fa or fa in pa_l or (pa_l in ("milk", "lactose") and fa == "dairy"):
                return pa
    return None


def _build_clinical_flags(report_data: Dict[str, Any]) -> Dict[str, Any]:
    flags: Dict[str, Any] = {
        "high_glucose": None,
        "high_cholesterol": None,
        "high_bp": None,
        "kidney_concern": None,
        "low_hemoglobin": None,
    }
    for ins in report_data.get("insights", []):
        name = (ins.get("test_name") or "").lower()
        status = (ins.get("status") or "").lower()
        val = ins.get("numeric_value")
        ref_txt = f"{ins['test_name']}: {ins['value']} {ins['unit']} ({ins['report_date']})"
        if ("glucose" in name or "hba1c" in name) and (status in ("high", "abnormal") or (val is not None and (("hba1c" in name and val >= 5.7) or ("glucose" in name and val >= 100)))):
            flags["high_glucose"] = flags["high_glucose"] or ref_txt
        if ("cholesterol" in name or "ldl" in name or "triglycerides" in name) and status in ("high", "abnormal"):
            flags["high_cholesterol"] = flags["high_cholesterol"] or ref_txt
        if ("creatinine" in name or "egfr" in name) and status in ("high", "low", "abnormal"):
            flags["kidney_concern"] = flags["kidney_concern"] or ref_txt
        if "hemoglobin" in name and status in ("low", "abnormal"):
            flags["low_hemoglobin"] = flags["low_hemoglobin"] or ref_txt

    lg = report_data.get("latest_glucose")
    if not flags["high_glucose"] and lg:
        g_val = float(lg.get("value_mg_dl") or 0)
        g_ctx = str(lg.get("context") or "").lower()
        if (g_ctx == "fasting" and g_val >= 100) or g_val >= 126:
            flags["high_glucose"] = "Glycemic control"

    lbp = report_data.get("latest_bp")
    if lbp and ((lbp.get("systolic") or 0) >= 130 or (lbp.get("diastolic") or 0) >= 85):
        flags["high_bp"] = "Blood pressure balance"

    cond_str = " ".join(report_data.get("conditions", [])).lower()
    if not flags["high_glucose"] and "diabetes" in cond_str:
        flags["high_glucose"] = "Recorded diabetes context"
    if not flags["high_bp"] and "hypertension" in cond_str:
        flags["high_bp"] = "Recorded blood pressure context"
    if not flags["low_hemoglobin"] and ("anemia" in cond_str or "anaemia" in cond_str):
        flags["low_hemoglobin"] = "Suspected iron-deficiency anemia"
    return flags


_FOOD_SPECIFIC_REASONS: Dict[str, str] = {
    "brown-rice-cooked": "Retains bran fibre for slower glucose release than polished white rice.",
    "jeera-rice": "Modest spiced rice side; pair with extra dal or sabzi to lower glycemic load.",
    "curd-rice": "Probiotic yogurt moderates rice glycemic response and aids gentle digestion.",
    "whole-wheat-roti": "Whole-grain wheat fibre supports steady energy and satiety without refined flour.",
    "steamed-idli": "Light fermented rice-lentil base; pair with sambar for added fibre and protein.",
    "plain-dosa": "Crisp fermented crepe; keep oil light and pair with vegetable sambar.",
    "masala-dosa": "Filling breakfast option; enjoy occasionally and balance with protein-rich sambar.",
    "dal-tadka": "Lentil protein and soluble fibre blunt post-meal glucose rise and add plant iron.",
    "moong-dal-cooked": "Easily digested plant protein and iron with low fat for steady energy.",
    "sambar": "Toor dal fibre plus tamarind Vitamin C helps support iron absorption.",
    "palak-paneer": "Combines spinach folate/iron with paneer protein; watch added ghee if limiting fat.",
    "rajma-curry": "High-fibre kidney beans deliver slow carbs, plant iron, and lasting fullness.",
    "mixed-veg-sabzi": "Seasonal vegetable micronutrients and fibre keep meal glycemic load low.",
    "plain-curd-yogurt": "Calcium-rich probiotic dairy; take separately from iron supplements or leafy meals.",
    "boiled-egg": "Complete, bioavailable protein with zero carbs to stabilize blood sugar.",
    "grilled-chicken-breast": "Lean high-protein main with minimal saturated fat and zero glycemic impact.",
    "grilled-fish": "Lean protein and heart-supportive fats without refined carbohydrates.",
    "banana-raw": "Convenient potassium and energy snack; pair with almonds to slow sugar uptake.",
    "apple-raw": "Pectin fibre slows fruit sugar absorption for a steady midday snack.",
    "guava-raw": "Rich in Vitamin C and fibre, boosting plant iron absorption while keeping sugars gentle.",
    "oats-cooked": "Beta-glucan soluble fibre helps blunt post-meal blood glucose spikes.",
    "toned-milk": "Low-fat calcium and protein base; keep away from iron-rich meals if supplementing.",
    "almonds-raw": "Healthy monounsaturated fats, magnesium, and protein prevent mid-meal sugar dips.",
    "peanut-butter": "Concentrated protein and healthy fats; keep to 1 tbsp with whole grains.",
    "ragi-roti": "Calcium- and iron-rich finger millet flatbread with high fibre for steady glucose.",
    "jowar-bhakri": "Gluten-free sorghum flatbread packed with dietary fibre and plant iron.",
    "bajra-roti": "Pearl millet provides 5.2 mg iron/100g plus slow-release complex carbs.",
    "rasam": "Light tomato-tamarind broth supplies Vitamin C to aid non-heme iron uptake.",
    "palak-spinach-greens": "Dense in plant iron (2.9 mg/100g) and Vitamin C to support hemoglobin levels.",
    "moong-dal-khichdi": "Balanced one-pot moong protein and fibre-rich vegetables for gentle digestion.",
    "vegetable-dalia": "Cracked whole wheat and veggies provide high fibre and steady morning energy.",
    "vegetable-millet-khichdi": "Millet + moong dal blend lowers glycemic load while adding dietary iron.",
    "sprouts-chana": "Sprouted lentils deliver high protein, plant iron, and natural Vitamin C.",
}


_LIMIT_SPECIFIC_COPY: Dict[str, tuple[str, str]] = {
    "sugary-soft-drink": (
        "Liquid added sugar spikes blood glucose rapidly without fibre or satiety.",
        "Glycemic balance",
    ),
    "gulab-jamun": (
        "Concentrated sugar syrup and ghee elevate blood glucose and triglycerides.",
        "Sugar & saturated fat",
    ),
    "deep-fried-samosa": (
        "Deep-fried refined pastry adds saturated fat and dense calories.",
        "Frying & fat",
    ),
    "plain-paratha": (
        "Added ghee/oil raises saturated fat compared with dry whole-wheat roti.",
        "Saturated fat",
    ),
    "steamed-white-rice": (
        "Higher glycemic load in large servings; pair small portions with dal or switch to brown rice.",
        "Glycemic balance",
    ),
}


def generate_nutrition_recommendations(
    patient_id: str,
    diet_type: Optional[str] = None,
) -> Dict[str, Any]:
    prefs = get_nutrition_preferences(patient_id)
    effective_diet = diet_type if diet_type in ("veg", "non_veg") else prefs["diet_type"]
    report_data = get_patient_report_insights(patient_id)
    flags = _build_clinical_flags(report_data)
    allergies = report_data.get("allergies", [])

    eat_candidates: List[Dict[str, Any]] = []
    limit_candidates: List[Dict[str, Any]] = []

    for food in FOOD_CATALOG:
        if effective_diet == "veg" and is_non_veg_food(food):
            continue

        allergy_hit = _food_conflicts_with_allergies(food, allergies)
        if allergy_hit:
            limit_candidates.append({
                "food_id": food["id"],
                "food_name": food["name"],
                "category": food["category"],
                "status": "Avoid (Allergy)",
                "image_url": _food_image_svg_data_uri(food["name"], "#FCEEEE", "#B42318"),
                "explanation": f"Excluded because your profile records an allergy to {allergy_hit}.",
                "relevant_report": f"Recorded allergy: {allergy_hit}",
                "source": food["source"],
            })
            continue

        fid = food["id"]
        # Foods to limit based on actual report findings
        if fid in ("sugary-soft-drink", "gulab-jamun"):
            if flags["high_glucose"] or flags["high_cholesterol"] or not report_data["connected"]:
                exp, rel_lbl = _LIMIT_SPECIFIC_COPY[fid]
                limit_candidates.append({
                    "food_id": food["id"],
                    "food_name": food["name"],
                    "category": food["category"],
                    "status": "Limit",
                    "image_url": _food_image_svg_data_uri(food["name"], "#FBF2DF", "#9A6918"),
                    "explanation": exp,
                    "relevant_report": rel_lbl,
                    "source": food["source"],
                })
            continue
        if fid in ("deep-fried-samosa", "plain-paratha"):
            if flags["high_cholesterol"] or flags["high_bp"] or flags["high_glucose"]:
                exp, rel_lbl = _LIMIT_SPECIFIC_COPY[fid]
                limit_candidates.append({
                    "food_id": food["id"],
                    "food_name": food["name"],
                    "category": food["category"],
                    "status": "Limit",
                    "image_url": _food_image_svg_data_uri(food["name"], "#FBF2DF", "#9A6918"),
                    "explanation": exp,
                    "relevant_report": rel_lbl,
                    "source": food["source"],
                })
            continue
        if fid == "steamed-white-rice" and flags["high_glucose"]:
            exp, rel_lbl = _LIMIT_SPECIFIC_COPY[fid]
            limit_candidates.append({
                "food_id": food["id"],
                "food_name": "Refined White Rice (Large Portions)",
                "category": "grain",
                "status": "Limit Portion",
                "image_url": _food_image_svg_data_uri("White Rice", "#FBF2DF", "#9A6918"),
                "explanation": exp,
                "relevant_report": rel_lbl,
                "source": food["source"],
            })
            continue

        # Recommended foods matched to findings with per-portion macros & unique reasons
        n = food["per_100g"]
        portion_calc = calculate_food_nutrition(food["id"], 1, food["serving_unit"])
        pn = portion_calc["nutrients"]
        p_kcal = round(float(pn.get("calories_kcal") or 0))
        p_prot = round(float(pn.get("protein_g") or 0))
        p_fib = round(float(pn.get("fiber_g") or 0))
        p_carb = round(float(pn.get("carbs_g") or 0))
        portion_str = f"1 {food['serving_unit']} (~{int(food['serving_grams_default'])}g)"

        rel_report = "General balanced nutrition"
        if flags["low_hemoglobin"] and ((n.get("iron_mg") or 0) >= 1.4 or (n.get("vitamin_c_mg") or 0) >= 10.0 or fid in ("sambar", "rasam")):
            rel_report = flags["low_hemoglobin"]
        elif flags["high_glucose"] and (n.get("fiber_g") or 0) >= 2.5 and (n.get("sugar_g") or 0) <= 9.0:
            rel_report = flags["high_glucose"]
        elif flags["high_cholesterol"] and (n.get("saturated_fat_g") or 0) <= 1.5 and ((n.get("fiber_g") or 0) >= 2.0 or (n.get("protein_g") or 0) >= 6.0):
            rel_report = flags["high_cholesterol"]
        elif flags["high_bp"] and (n.get("sodium_mg") or 0) <= 220:
            rel_report = flags["high_bp"]

        reason_text = _FOOD_SPECIFIC_REASONS.get(fid) or "Balanced whole-food choice with natural micronutrients."

        alts = [
            f["name"]
            for f in FOOD_CATALOG
            if f["id"] != fid
            and f["category"] == food["category"]
            and not (effective_diet == "veg" and is_non_veg_food(f))
            and not _food_conflicts_with_allergies(f, allergies)
        ][:2]

        eat_candidates.append({
            "food_id": food["id"],
            "food_name": food["name"],
            "category": food["category"],
            "diet_type": "non_veg" if is_non_veg_food(food) else "veg",
            "status": "Recommended",
            "image_url": _food_image_svg_data_uri(food["name"], "#EAF4EE", "#173B45"),
            "per_portion": {
                "calories_kcal": p_kcal,
                "protein_g": p_prot,
                "carbs_g": p_carb,
                "fiber_g": p_fib,
                "portion": portion_str,
            },
            "benefits": [
                f"{p_kcal} kcal · {p_prot}g protein · {p_fib}g fibre",
                reason_text,
            ],
            "why_recommended": reason_text,
            "relevant_report": rel_report,
            "suggested_portion": portion_str,
            "alternatives": alts,
            "source": food["source"],
        })

    # Prioritize anemia/glucose/context-matched items & non-veg items when non_veg is selected
    eat_candidates.sort(
        key=lambda x: (
            0 if "General balanced" not in x["relevant_report"] else 1,
            0 if (effective_diet == "non_veg" and x["diet_type"] == "non_veg") else 1,
            0 if x["food_id"] in ("palak-spinach-greens", "guava-raw", "sprouts-chana", "dal-tadka", "moong-dal-cooked", "ragi-roti", "whole-wheat-roti") else 1,
        )
    )

    rec_id = uuid.uuid4().hex
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO nutrition_recommendations
               (id, patient_id, diet_type, report_context_json, eat_list_json, limit_list_json, provenance, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                rec_id,
                patient_id,
                effective_diet,
                json.dumps(report_data.get("insights", [])[:6]),
                json.dumps(eat_candidates[:12]),
                json.dumps(limit_candidates[:8]),
                "evidence_supported" if report_data["connected"] else "ai_suggested",
                _now_iso(),
            ),
        )
        conn.commit()

    return {
        "id": rec_id,
        "patient_id": patient_id,
        "diet_type": effective_diet,
        "reports_connected": report_data["connected"],
        "eat_recommendations": eat_candidates,
        "limit_recommendations": limit_candidates,
        "allergies_checked": allergies,
        "provenance": "evidence_supported" if report_data["connected"] else "general_guidance",
    }


def get_or_generate_meal_plan(
    patient_id: str,
    diet_type: Optional[str] = None,
    variation_seed: int = 0,
    plan_type: str = "daily",
    force_regenerate: bool = False,
) -> Dict[str, Any]:
    prefs = get_nutrition_preferences(patient_id)
    effective_diet = diet_type if diet_type in ("veg", "non_veg") else prefs["diet_type"]
    today_str = date.today().isoformat()

    if not force_regenerate:
        with sqlite_db.connect() as conn:
            row = conn.execute(
                """SELECT * FROM nutrition_meal_plans
                   WHERE patient_id = ? AND plan_date = ? AND diet_type = ? AND plan_type = ?
                   ORDER BY created_at DESC LIMIT 1""",
                (patient_id, today_str, effective_diet, plan_type),
            ).fetchone()
        if row:
            cached_meals = json.loads(row["meals_json"] or "[]")
            # Re-generate if cached legacy plan had unrealistic under-eating totals (<1200 kcal/day)
            day_meals = cached_meals[:5] if plan_type == "weekly" else cached_meals
            day_kcal = sum(float(m.get("calories_kcal") or 0) for m in day_meals)
            if day_kcal >= 1200:
                return {
                    "id": row["id"],
                    "patient_id": patient_id,
                    "plan_date": row["plan_date"],
                    "diet_type": row["diet_type"],
                    "plan_type": row["plan_type"],
                    "variation_seed": row["variation_seed"],
                    "meals": cached_meals,
                    "daily_totals": {
                        "calories_kcal": sum(round(float(m.get("calories_kcal") or 0)) for m in day_meals),
                        "protein_g": sum(round(float(m.get("protein_g") or 0)) for m in day_meals),
                        "carbs_g": sum(round(float(m.get("carbs_g") or 0)) for m in day_meals),
                        "fat_g": sum(round(float(m.get("fat_g") or 0)) for m in day_meals),
                        "fiber_g": sum(round(float(m.get("fiber_g") or 0)) for m in day_meals),
                    },
                    "created_at": row["created_at"],
                }

    report_data = get_patient_report_insights(patient_id)
    flags = _build_clinical_flags(report_data)
    recs = generate_nutrition_recommendations(patient_id, diet_type=effective_diet)
    allergies = recs.get("allergies_checked", [])

    def _compose_meal(items: List[tuple[str, float, str]], label: str, portion_desc: str, why: str) -> Optional[Dict[str, Any]]:
        cal = pro = carb = fat = fib = 0.0
        primary = None
        sources = []
        for fid, qty, unit in items:
            f = get_food_by_id(fid)
            if not f:
                return None
            if effective_diet == "veg" and is_non_veg_food(f):
                return None
            if _food_conflicts_with_allergies(f, allergies):
                return None
            calc = calculate_food_nutrition(fid, qty, unit)
            if primary is None:
                primary = f
            cal += float(calc["nutrients"].get("calories_kcal") or 0)
            pro += float(calc["nutrients"].get("protein_g") or 0)
            carb += float(calc["nutrients"].get("carbs_g") or 0)
            fat += float(calc["nutrients"].get("fat_g") or 0)
            fib += float(calc["nutrients"].get("fiber_g") or 0)
            sources.append(f["source"])
        if not primary:
            return None
        return {
            "food_id": primary["id"],
            "food_name": label,
            "portion": portion_desc,
            "calories_kcal": round(cal, 1),
            "protein_g": round(pro, 1),
            "carbs_g": round(carb, 1),
            "fat_g": round(fat, 1),
            "fiber_g": round(fib, 1),
            "image_url": _food_image_svg_data_uri(label, "#EAF4EE", "#173B45"),
            "alternatives": [],
            "source": sources[0],
            "why_suitable": why,
        }

    iron_focus = bool(flags.get("low_hemoglobin"))

    breakfast_templates = [
        ([("steamed-idli", 3, "piece"), ("sambar", 1.5, "katori")], "Steamed Idli + Vegetable Sambar", "3 idlis + 1.5 katori sambar", "Fermented idlis paired with tamarind-rich sambar for fibre and plant iron support."),
        ([("oats-cooked", 1.5, "cup"), ("toned-milk", 200, "ml"), ("almonds-raw", 10, "piece")], "Oats Porridge + Toned Milk & Almonds", "1.5 cups oats + 200ml milk + 10 almonds", "Soluble beta-glucan oats with steady protein and healthy fats."),
        ([("vegetable-dalia", 1.5, "katori"), ("plain-curd-yogurt", 1, "katori")], "Vegetable Dalia + Plain Curd", "1.5 katori dalia + 1 katori curd", "High-fibre cracked wheat breakfast for steady morning blood sugar."),
        ([("plain-dosa", 2, "piece"), ("sambar", 1.5, "katori")], "Plain Dosa + Vegetable Sambar", "2 medium dosas + 1.5 katori sambar", "Balanced South Indian breakfast combining complex carbs, lentils, and vegetables."),
        ([("boiled-egg", 2, "piece"), ("whole-wheat-roti", 2, "piece")], "Boiled Eggs + Whole Wheat Rotis", "2 boiled eggs + 2 rotis", "High-protein morning meal with zero added sugar."),
    ]
    morning_snack_templates = [
        ([("guava-raw", 1.5, "piece"), ("almonds-raw", 12, "piece")], "Fresh Guava + Raw Almonds", "1.5 medium guava + 12 almonds", "Vitamin C from guava aids iron absorption while almonds stabilize glucose."),
        ([("sprouts-chana", 1.5, "katori"), ("guava-raw", 1, "piece")], "Moong & Chana Sprouts + Guava", "1.5 katori sprouts + 1 guava", "Plant iron and protein paired with Vitamin C for anemia & glycemic support."),
        ([("apple-raw", 1, "piece"), ("almonds-raw", 12, "piece")], "Apple + Raw Almonds", "1 medium apple + 12 almonds", "Pectin fibre and healthy fats prevent mid-morning energy dips."),
    ]
    lunch_templates = [
        ([("moong-dal-khichdi", 1.5, "katori"), ("palak-spinach-greens", 1, "katori"), ("plain-curd-yogurt", 1, "katori")], "Moong Dal Khichdi + Palak Greens & Curd", "1.5 katori khichdi + 1 katori palak + 1 katori curd", "Iron-rich spinach and moong protein with steady complex carbohydrates."),
        ([("brown-rice-cooked", 1.5, "katori"), ("dal-tadka", 1, "katori"), ("palak-spinach-greens", 1, "katori")], "Brown Rice + Dal Tadka + Palak Stir-Fry", "1.5 katori brown rice + 1 katori dal + 1 katori palak", "Whole-grain fibre with lentil protein and leafy greens."),
        ([("rajma-curry", 1.5, "katori"), ("brown-rice-cooked", 1, "katori"), ("mixed-veg-sabzi", 1, "katori")], "Rajma Masala + Brown Rice + Mixed Sabzi", "1.5 katori rajma + 1 katori brown rice + 1 katori sabzi", "High-fibre kidney beans deliver plant iron and lasting midday fullness."),
        ([("grilled-chicken-breast", 1.5, "serving"), ("brown-rice-cooked", 1.25, "katori"), ("palak-spinach-greens", 1, "katori")], "Grilled Chicken + Brown Rice + Palak", "150g chicken + 1.25 katori brown rice + 1 katori palak", "Lean complete protein paired with whole grains and iron-rich spinach."),
    ]
    evening_snack_templates = [
        ([("sprouts-chana", 1.5, "katori"), ("rasam", 1, "katori")], "Moong & Chana Sprouts + Tomato Rasam", "1.5 katori sprouts + 1 katori rasam", "Plant iron and Vitamin C bridge late-afternoon hunger cleanly."),
        ([("plain-curd-yogurt", 1, "katori"), ("almonds-raw", 14, "piece")], "Plain Curd + Raw Almonds", "1 katori curd + 14 almonds", "Probiotic protein and magnesium with minimal glycemic impact."),
        ([("banana-raw", 1, "piece"), ("peanut-butter", 1, "tbsp")], "Banana + Unsalted Peanut Butter", "1 medium banana + 1 tbsp peanut butter", "Potassium paired with healthy fats to blunt rapid sugar absorption."),
    ]
    dinner_templates = [
        ([("whole-wheat-roti", 2, "piece"), ("dal-tadka", 1.25, "katori"), ("palak-spinach-greens", 1, "katori")], "Whole Wheat Rotis + Dal Tadka + Palak", "2 medium rotis + 1.25 katori dal + 1 katori palak", "Light whole-grain dinner rich in lentil protein, fibre, and leafy iron."),
        ([("ragi-roti", 2, "piece"), ("moong-dal-cooked", 1.25, "katori"), ("mixed-veg-sabzi", 1, "katori")], "Ragi Rotis + Moong Dal + Mixed Veg Sabzi", "2 ragi rotis + 1.25 katori dal + 1 katori sabzi", "Iron- and calcium-rich millet rotis for gentle overnight blood sugar."),
        ([("jowar-bhakri", 2, "piece"), ("dal-tadka", 1, "katori"), ("rasam", 1, "katori")], "Jowar Bhakri + Dal Tadka + Rasam", "2 bhakris + 1 katori dal + 1 katori rasam", "High-fibre sorghum paired with lentil protein and Vitamin C rasam."),
        ([("vegetable-millet-khichdi", 1.5, "katori"), ("palak-spinach-greens", 1, "katori"), ("plain-curd-yogurt", 1, "katori")], "Vegetable Millet Khichdi + Palak & Curd", "1.5 katori khichdi + 1 katori palak + 1 katori curd", "Easy-to-digest evening millet bowl with leafy iron and probiotic dairy."),
        ([("grilled-fish", 1.5, "serving"), ("whole-wheat-roti", 2, "piece"), ("palak-spinach-greens", 1, "katori")], "Grilled Fish + Whole Wheat Rotis + Palak", "180g fish + 2 rotis + 1 katori palak", "Lean fish protein with whole-grain fibre and spinach."),
    ]

    if iron_focus:
        # Place Vitamin C + iron pairings first when Suspected Iron-Deficiency Anemia is present
        morning_snack_templates = [morning_snack_templates[0], morning_snack_templates[1], morning_snack_templates[2]]

    def _pick_meal(pool: List[tuple], offset: int) -> Dict[str, Any]:
        valid = []
        for items, label, portion_desc, why in pool:
            m = _compose_meal(items, label, portion_desc, why)
            if m:
                valid.append(m)
        if not valid:
            # Safe allergy-free fallback using oats or brown rice
            valid = [_compose_meal([("brown-rice-cooked", 2, "katori"), ("moong-dal-cooked", 1.5, "katori")], "Brown Rice + Moong Dal", "2 katori rice + 1.5 katori dal", "Balanced plant protein and whole-grain fibre.")]
        return valid[(offset + variation_seed) % len(valid)]

    def _build_day(day_idx: int, label_prefix: str = "") -> List[Dict[str, Any]]:
        b = _pick_meal(breakfast_templates, day_idx)
        ms = _pick_meal(morning_snack_templates, day_idx)
        l = _pick_meal(lunch_templates, day_idx)
        es = _pick_meal(evening_snack_templates, day_idx)
        d = _pick_meal(dinner_templates, day_idx)
        return [
            {"slot": f"{label_prefix}Breakfast", **b},
            {"slot": f"{label_prefix}Morning Snack", **ms},
            {"slot": f"{label_prefix}Lunch", **l},
            {"slot": f"{label_prefix}Evening Snack", **es},
            {"slot": f"{label_prefix}Dinner", **d},
        ]

    if plan_type == "weekly":
        meals = []
        for d_i in range(7):
            meals.extend(_build_day(d_i, f"Day {d_i + 1} · "))
    else:
        meals = _build_day(0)

    first_day = meals[:5]
    daily_totals = {
        "calories_kcal": sum(round(float(m.get("calories_kcal") or 0)) for m in first_day),
        "protein_g": sum(round(float(m.get("protein_g") or 0)) for m in first_day),
        "carbs_g": sum(round(float(m.get("carbs_g") or 0)) for m in first_day),
        "fat_g": sum(round(float(m.get("fat_g") or 0)) for m in first_day),
        "fiber_g": sum(round(float(m.get("fiber_g") or 0)) for m in first_day),
    }

    plan_id = uuid.uuid4().hex
    ts = _now_iso()
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO nutrition_meal_plans
               (id, patient_id, plan_date, diet_type, plan_type, meals_json, variation_seed, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (plan_id, patient_id, today_str, effective_diet, plan_type, json.dumps(meals), variation_seed, ts),
        )
        conn.commit()

    return {
        "id": plan_id,
        "patient_id": patient_id,
        "plan_date": today_str,
        "diet_type": effective_diet,
        "plan_type": plan_type,
        "variation_seed": variation_seed,
        "meals": meals,
        "daily_totals": daily_totals,
        "created_at": ts,
    }


def recognize_food_from_image(
    patient_id: str,
    image_bytes: bytes,
    filename: str,
    mime_type: str,
) -> Dict[str, Any]:
    """Validate uploaded/captured food image and invoke a configured vision model if available.
    Never fabricates recognition results when no vision model is configured."""
    allowed_mime = {"image/jpeg", "image/png", "image/webp"}
    if mime_type not in allowed_mime:
        raise ValueError("Unsupported image format. Please upload JPEG, PNG, or WEBP.")
    if not image_bytes or len(image_bytes) > 10 * 1024 * 1024:
        raise ValueError("Image must be non-empty and under 10 MB.")

    ext = ".jpg" if "jpeg" in mime_type else (".png" if "png" in mime_type else ".webp")
    rec_id = uuid.uuid4().hex
    rel_name = f"{patient_id}_{rec_id}{ext}"
    save_path = NUTRITION_UPLOAD_DIR / rel_name
    save_path.write_bytes(image_bytes)
    image_ref = f"nutrition/{rel_name}"

    vision_model = (settings.ai_vision_model or settings.ollama_vision_model or "").strip()
    identified: List[Dict[str, Any]] = []
    confidence = 0.0
    model_used = ""
    vision_available = bool(vision_model)
    message = ""

    if not vision_available:
        status = "unavailable"
        message = (
            "No AI vision model is configured (set AI_VISION_MODEL or OLLAMA_VISION_MODEL in .env). "
            "Your photo was saved safely — please select or search the food manually below to confirm."
        )
    else:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        prompt = (
            "Identify the primary food dish visible in this photo and estimate a rough household portion. "
            "Respond ONLY with JSON: {\"food_name\": \"...\", \"quantity\": 1, \"unit\": \"serving\", \"confidence\": 0.75}."
        )
        try:
            from io import BytesIO
            from PIL import Image

            with Image.open(BytesIO(image_bytes)) as img:
                img.verify()

            if settings.ai_provider.lower() in ("groq", "openai") and (settings.ai_provider_api_key or settings.groq_api_key):
                api_key = settings.ai_provider_api_key or settings.groq_api_key
                base_url = "https://api.groq.com/openai/v1" if settings.ai_provider.lower() == "groq" else "https://api.openai.com/v1"
                resp = httpx.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": vision_model,
                        "messages": [{
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                            ],
                        }],
                        "temperature": 0.1,
                    },
                    timeout=35.0,
                )
                resp.raise_for_status()
                raw_txt = strip_thinking(resp.json()["choices"][0]["message"]["content"])
                model_used = f"{settings.ai_provider}:{vision_model}"
            else:
                with httpx.Client(timeout=60.0, trust_env=False) as client:
                    resp = client.post(
                        f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                        json={
                            "model": vision_model,
                            "messages": [{"role": "user", "content": prompt, "images": [b64]}],
                            "think": False,
                            "stream": False,
                            "keep_alive": getattr(settings, "ollama_keep_alive", "30m"),
                            "options": {
                                "num_ctx": int(settings.ollama_context_length),
                                "temperature": 0.1,
                            },
                        },
                    )
                resp.raise_for_status()
                raw_txt = strip_thinking(resp.json().get("message", {}).get("content", ""))
                model_used = f"ollama:{vision_model}"

            parsed = json.loads(raw_txt[raw_txt.find("{"):raw_txt.rfind("}") + 1])
            guess_name = str(parsed.get("food_name") or "").strip()
            qty = float(parsed.get("quantity") or 1.0)
            unit = str(parsed.get("unit") or "serving")
            confidence = float(parsed.get("confidence") or 0.65)
            matches = search_foods(query=guess_name, limit=3)
            for m in matches:
                calc = calculate_food_nutrition(m["id"], qty, unit)
                identified.append({**calc, "guessed_name": guess_name, "confidence": confidence})
            status = "pending_confirmation"
            message = f"Identified '{guess_name}' (estimated portion; please verify and confirm before saving)."
        except Exception as exc:
            logger.warning("Vision food recognition unavailable/failed: %s", exc)
            status = "unavailable"
            vision_available = False
            message = "Vision model could not analyze this photo right now. Please select the food manually below."

    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO food_recognition_records
               (id, patient_id, image_path, identified_items_json, confidence, status, model_used, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (rec_id, patient_id, image_ref, json.dumps(identified), confidence, status, model_used, _now_iso()),
        )
        conn.commit()

    return {
        "recognition_id": rec_id,
        "image_ref": image_ref,
        "vision_available": vision_available,
        "status": status,
        "model_used": model_used,
        "confidence": confidence,
        "identified_items": identified,
        "message": message,
        "fallback_candidates": FOOD_CATALOG[:8] if not identified else [],
    }


def get_nutrition_chat_history(patient_id: str, limit: int = 30) -> List[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            """SELECT id, role, content, citations_json, created_at
               FROM nutrition_chat_history
               WHERE patient_id = ?
               ORDER BY created_at ASC LIMIT ?""",
            (patient_id, limit),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            "citations": json.loads(r["citations_json"] or "[]"),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def ask_nutrition_ai(patient_id: str, message: str) -> Dict[str, Any]:
    q = (message or "").strip()
    if not q:
        raise ValueError("Question cannot be empty.")

    user_msg_id = uuid.uuid4().hex
    ts_user = _now_iso()

    prefs = get_nutrition_preferences(patient_id)
    reports = get_patient_report_insights(patient_id)
    today_log = get_daily_food_log(patient_id)
    history = get_food_diary_history(patient_id, days=7)
    recs = generate_nutrition_recommendations(patient_id, diet_type=prefs["diet_type"])

    rag_chunks: List[Dict[str, Any]] = []
    try:
        from app.services.rag import medical_knowledge_rag
        rag_chunks = medical_knowledge_rag.search(f"nutrition diet {q}", limit=3)
    except Exception:
        rag_chunks = []

    report_lines = [
        f"- {i['test_name']}: {i['value']} {i['unit']} (Ref: {i['reference_range']}, Status: {i['status']}, Date: {i['report_date']})"
        for i in reports.get("insights", [])[:8]
    ]
    if not report_lines:
        if reports.get("latest_glucose"):
            lg = reports["latest_glucose"]
            report_lines.append(f"- Blood Glucose ({lg.get('context', 'recorded')}): {lg['value_mg_dl']} mg/dL")
        if reports.get("latest_bp"):
            lbp = reports["latest_bp"]
            report_lines.append(f"- Blood Pressure: {lbp['systolic']}/{lbp['diastolic']} mmHg")
        for cond in reports.get("conditions", [])[:4]:
            report_lines.append(f"- Recorded condition: {cond}")

    diary_lines = [
        f"- {e['meal_type']}: {e['food_name']} ({e['quantity']} {e['unit']}, {round(float(e['nutrients'].get('calories_kcal') or 0))} kcal)"
        for e in today_log.get("entries", [])
    ]
    eat_top = ", ".join(r["food_name"] for r in recs["eat_recommendations"][:4])
    limit_top = ", ".join(r["food_name"] for r in recs["limit_recommendations"][:3])
    food_allergies = reports.get("food_allergies") or []
    rag_text = "\n".join(f"[{c.get('title', 'Source')}] {c.get('text', '')}" for c in rag_chunks)

    system_prompt = (
        "You are Inochi Nutrition AI. Answer the patient's food question clearly and concisely (max 4 short bullet points, "
        "no large markdown tables) using ONLY their authorised clinical context, food allergies, dietary preference, and today's food diary. "
        "Never fabricate lab results, never claim a food cures disease, and explain WHAT to eat and WHY.\n"
        f"Diet preference: {prefs['diet_type']}\n"
        f"Food Allergies: {', '.join(food_allergies) if food_allergies else 'None recorded'}\n"
        f"Clinical & Lab Context:\n{chr(10).join(report_lines) if report_lines else 'Standard adult preventive profile.'}\n"
        f"Today's Food Diary:\n{chr(10).join(diary_lines) if diary_lines else 'No meals logged today yet.'}\n"
        f"Top Supportive Foods: {eat_top}\n"
        f"Foods to Limit: {limit_top or 'None flagged'}\n"
        f"Nutrition Knowledge Snippets:\n{rag_text or 'Standard dietary guidance.'}"
    )

    ai_used = False
    model_name = "deterministic_fallback"
    try:
        resp = ai_manager.chat(
            ChatRequest(
                request_id=str(uuid.uuid4()),
                messages=[
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content=q),
                ],
                model=settings.ai_model or None,
            )
        )
        answer_text = (resp.content or "").strip()
        if answer_text:
            ai_used = True
            model_name = getattr(resp, "model", None) or settings.ollama_model
    except Exception as exc:
        logger.warning("Nutrition AI LLM call failed, using deterministic fallback: %s", exc)
        answer_text = ""

    if not answer_text:
        eaten_today = ", ".join(e["food_name"] for e in today_log.get("entries", [])) or "no meals logged yet today"
        ctx_parts: List[str] = []
        if reports["insights"]:
            ctx_parts.extend(f"{i['test_name']} ({i['value']} {i['unit']})" for i in reports["insights"][:2])
        if reports.get("latest_glucose"):
            lg = reports["latest_glucose"]
            ctx_parts.append(f"Blood glucose {lg['value_mg_dl']} mg/dL")
        if reports.get("conditions"):
            ctx_parts.append(", ".join(reports["conditions"][:2]))
        ctx_summary = "; ".join(ctx_parts) if ctx_parts else "your saved health profile"
        allergy_note = f"Food allergies excluded: {', '.join(food_allergies)}." if food_allergies else "No food allergies recorded."
        bullets = [
            f"- **Profile context:** Tailored to {ctx_summary} ({prefs['diet_type'].replace('_', '-')} preference; {allergy_note})",
            f"- **Today's diary:** {eaten_today}.",
            f"- **Supportive options:** {eat_top}.",
        ]
        if limit_top:
            bullets.append(f"- **Keep light / limit:** {limit_top}.")
        answer_text = "\n".join(bullets)

    asst_msg_id = uuid.uuid4().hex
    ts_asst = _now_iso()
    citations = [{"title": c.get("title", ""), "source_id": c.get("source_id", "")} for c in rag_chunks]

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO nutrition_chat_history (id, patient_id, role, content, citations_json, created_at) VALUES (?,?,?,?,?,?)",
            (user_msg_id, patient_id, "user", q, "[]", ts_user),
        )
        conn.execute(
            "INSERT INTO nutrition_chat_history (id, patient_id, role, content, citations_json, created_at) VALUES (?,?,?,?,?,?)",
            (asst_msg_id, patient_id, "assistant", answer_text, json.dumps(citations), ts_asst),
        )
        conn.commit()

    return {
        "id": asst_msg_id,
        "patient_id": patient_id,
        "answer": answer_text,
        "ai_generated": ai_used,
        "guidance_mode": "ai" if ai_used else "rule_based",
        "model": model_name,
        "citations": citations,
        "used_reports_count": len(reports.get("insights", [])),
        "used_diary_entries_today": today_log.get("entry_count", 0),
        "created_at": ts_asst,
    }
