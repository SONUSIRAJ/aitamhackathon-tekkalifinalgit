"""
SUB ROSA Medication Intelligence & Safety Service.

Deterministic medication normalization, duplicate active-ingredient detection,
pairwise drug-drug interaction checks, allergy cross-sensitivity warnings,
and Qdrant Medical RAG evidence linking.

Design informed by MIT-licensed pillchecker-api (OCR/dosage normalization) and
medsafe (RxNorm/OpenFDA source-traceable safety briefing architecture).

CLINICAL SAFETY RULES:
  - Never autonomously prescribe medication, select dosages, or advise starting,
    stopping, or changing a prescribed treatment.
  - All warnings are informational decision-support aids requiring clinician or
    pharmacist review.
  - Always state limitations and provenance/confidence on every finding.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DB_PATH = Path(__file__).resolve().parents[2] / "runtime_data" / "subrosa.db"

_PREFIX_RE = re.compile(
    r"^(?:tab\.?|tablet\.?|cap\.?|capsule\.?|syp\.?|syr\.?|syrup\.?|"
    r"inj\.?|injection\.?|drops?\.?|oint\.?|ointment\.?|cream\.?|gel\.?|"
    r"susp\.?|suspension\.?|sol\.?|solution\.?|t\.)\s+",
    re.IGNORECASE,
)
_STRENGTH_RE = re.compile(
    r"\s+\d+(?:\.\d+)?\s*(?:mg|mcg|µg|ug|ml|g|iu|units?|%|mmol|meq)(?:/\d+(?:\.\d+)?\s*(?:mg|ml))?.*$",
    re.IGNORECASE,
)
_INVISIBLE_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")

# Standardized brand/alias -> list of generic active ingredients (lowercase)
_BRAND_INGREDIENT_MAP: Dict[str, List[str]] = {
    "paracetamol": ["acetaminophen"],
    "acetaminophen": ["acetaminophen"],
    "dolo": ["acetaminophen"],
    "crocin": ["acetaminophen"],
    "calpol": ["acetaminophen"],
    "tylenol": ["acetaminophen"],
    "combiflam": ["ibuprofen", "acetaminophen"],
    "ibuprofen": ["ibuprofen"],
    "brufen": ["ibuprofen"],
    "advil": ["ibuprofen"],
    "diclofenac": ["diclofenac"],
    "voveran": ["diclofenac"],
    "naproxen": ["naproxen"],
    "aspirin": ["aspirin"],
    "ecosprin": ["aspirin"],
    "disprin": ["aspirin"],
    "amoxicillin": ["amoxicillin"],
    "mox": ["amoxicillin"],
    "augmentin": ["amoxicillin", "clavulanate"],
    "azithromycin": ["azithromycin"],
    "azithral": ["azithromycin"],
    "cefixime": ["cefixime"],
    "zifi": ["cefixime"],
    "ciprofloxacin": ["ciprofloxacin"],
    "ciplox": ["ciprofloxacin"],
    "metformin": ["metformin"],
    "glycomet": ["metformin"],
    "glucophage": ["metformin"],
    "glimepiride": ["glimepiride"],
    "amaryl": ["glimepiride"],
    "atorvastatin": ["atorvastatin"],
    "atorva": ["atorvastatin"],
    "lipitor": ["atorvastatin"],
    "rosuvastatin": ["rosuvastatin"],
    "rosuvas": ["rosuvastatin"],
    "simvastatin": ["simvastatin"],
    "telmisartan": ["telmisartan"],
    "telma": ["telmisartan"],
    "losartan": ["losartan"],
    "lisinopril": ["lisinopril"],
    "amlodipine": ["amlodipine"],
    "amlong": ["amlodipine"],
    "furosemide": ["furosemide"],
    "lasix": ["furosemide"],
    "pantoprazole": ["pantoprazole"],
    "pan": ["pantoprazole"],
    "pantocid": ["pantoprazole"],
    "omeprazole": ["omeprazole"],
    "omez": ["omeprazole"],
    "clopidogrel": ["clopidogrel"],
    "clopilet": ["clopidogrel"],
    "plavix": ["clopidogrel"],
    "warfarin": ["warfarin"],
    "warf": ["warfarin"],
    "coumadin": ["warfarin"],
    "levothyroxine": ["levothyroxine"],
    "thyronorm": ["levothyroxine"],
    "eltroxin": ["levothyroxine"],
    "cetirizine": ["cetirizine"],
    "cetzine": ["cetirizine"],
    "montelukast": ["montelukast"],
    "montair": ["montelukast"],
    "sulfamethoxazole": ["sulfamethoxazole"],
    "bactrim": ["sulfamethoxazole", "trimethoprim"],
}

# Drug class tags for allergy cross-sensitivity checking
_INGREDIENT_CLASSES: Dict[str, List[str]] = {
    "amoxicillin": ["penicillin", "beta-lactam", "antibiotic"],
    "ampicillin": ["penicillin", "beta-lactam", "antibiotic"],
    "clavulanate": ["beta-lactam"],
    "ibuprofen": ["nsaid", "nonsteroidal anti-inflammatory"],
    "diclofenac": ["nsaid", "nonsteroidal anti-inflammatory"],
    "naproxen": ["nsaid", "nonsteroidal anti-inflammatory"],
    "aspirin": ["nsaid", "salicylate", "antiplatelet"],
    "sulfamethoxazole": ["sulfa", "sulfonamide"],
    "furosemide": ["sulfonamide-derived"],
    "glimepiride": ["sulfonylurea", "sulfonamide-derived"],
    "acetaminophen": ["acetaminophen", "paracetamol"],
}

# Curated pairwise drug-drug interaction rules (frozenset of 2 canonical ingredients)
_INTERACTION_RULES: List[Dict[str, Any]] = [
    {
        "pair": ("warfarin", "aspirin"),
        "severity": "major",
        "summary": "Increased risk of gastrointestinal and systemic bleeding when anticoagulants are combined with aspirin.",
        "guidance": "Do not combine or stop either medicine without explicit physician/hematology supervision.",
        "source": "FDA DailyMed / Clinical Pharmacology Interaction Reference",
    },
    {
        "pair": ("warfarin", "ibuprofen"),
        "severity": "major",
        "summary": "NSAIDs with warfarin increase bleeding risk and may elevate INR.",
        "guidance": "Consult your prescribing clinician or pharmacist before taking ibuprofen alongside warfarin.",
        "source": "FDA DailyMed / Clinical Pharmacology Interaction Reference",
    },
    {
        "pair": ("warfarin", "diclofenac"),
        "severity": "major",
        "summary": "Diclofenac combined with warfarin significantly increases gastrointestinal bleeding risk.",
        "guidance": "Seek clinician or pharmacist review before co-administering.",
        "source": "FDA DailyMed / Clinical Pharmacology Interaction Reference",
    },
    {
        "pair": ("clopidogrel", "omeprazole"),
        "severity": "moderate",
        "summary": "Omeprazole inhibits CYP2C19 activation of clopidogrel, potentially reducing antiplatelet effectiveness.",
        "guidance": "Ask your cardiologist/clinician whether an alternative acid reducer such as pantoprazole is preferred.",
        "source": "FDA Boxed/Label Guidance for Clopidogrel",
    },
    {
        "pair": ("clopidogrel", "aspirin"),
        "severity": "moderate",
        "summary": "Dual antiplatelet therapy increases bleeding risk; often prescribed intentionally post-cardiac procedure.",
        "guidance": "Confirm with your cardiologist that dual therapy is currently intended and monitor for unusual bruising or bleeding.",
        "source": "Clinical Cardiology / DailyMed Reference",
    },
    {
        "pair": ("telmisartan", "ibuprofen"),
        "severity": "moderate",
        "summary": "NSAIDs may blunt blood-pressure lowering effects of ARBs and increase kidney strain, especially if dehydrated.",
        "guidance": "Discuss pain-relief options and kidney monitoring with your clinician.",
        "source": "Clinical Pharmacology Interaction Reference",
    },
    {
        "pair": ("lisinopril", "ibuprofen"),
        "severity": "moderate",
        "summary": "NSAIDs can reduce ACE-inhibitor antihypertensive efficacy and increase risk of acute kidney injury.",
        "guidance": "Consult your clinician before regular NSAID use with lisinopril.",
        "source": "Clinical Pharmacology Interaction Reference",
    },
    {
        "pair": ("atorvastatin", "azithromycin"),
        "severity": "minor",
        "summary": "Macrolide co-administration warrants awareness for rare muscle aches or statin-related myopathy.",
        "guidance": "Report unexplained muscle pain or weakness to your doctor.",
        "source": "Clinical Pharmacology Reference",
    },
    {
        "pair": ("simvastatin", "azithromycin"),
        "severity": "moderate",
        "summary": "Potential increase in statin exposure and muscle-related side effects.",
        "guidance": "Report unexplained muscle pain or dark urine promptly to your clinician.",
        "source": "Clinical Pharmacology Reference",
    },
    {
        "pair": ("metformin", "ciprofloxacin"),
        "severity": "moderate",
        "summary": "Fluoroquinolones can occasionally cause blood glucose fluctuations (high or low) when taken with diabetes medicines.",
        "guidance": "Monitor blood glucose closely during antibiotic therapy and inform your doctor.",
        "source": "FDA Fluoroquinolone Safety Communication",
    },
    {
        "pair": ("metformin", "furosemide"),
        "severity": "moderate",
        "summary": "Loop diuretics may alter renal clearance and blood glucose control.",
        "guidance": "Periodic kidney function and blood sugar monitoring by your clinician is advised.",
        "source": "Clinical Pharmacology Reference",
    },
    {
        "pair": ("ibuprofen", "aspirin"),
        "severity": "moderate",
        "summary": "Ibuprofen may interfere with the antiplatelet effect of low-dose aspirin and increase GI irritation.",
        "guidance": "Ask your doctor or pharmacist about timing or safer alternatives.",
        "source": "FDA Aspirin-Ibuprofen Guidance",
    },
]


def _load_catalog_lookup(db_path: Path = DB_PATH) -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    if not db_path.exists():
        return lookup
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT generic_name, brand_names_json FROM medicine_catalog").fetchall()
        conn.close()
        for r in rows:
            gen = str(r["generic_name"] or "").strip().lower()
            if not gen:
                continue
            lookup[gen] = gen
            for b in json.loads(r["brand_names_json"] or "[]"):
                b_low = str(b).strip().lower()
                if b_low:
                    lookup[b_low] = gen
    except Exception:
        pass
    return lookup


def normalize_medication_entry(raw_name: str, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Clean OCR/user medicine text, extract strength if present, and resolve active ingredients."""
    cleaned = _INVISIBLE_RE.sub("", str(raw_name or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    strength_match = _STRENGTH_RE.search(cleaned)
    strength = strength_match.group(0).strip() if strength_match else ""

    base = _PREFIX_RE.sub("", cleaned)
    base = re.sub(r"\s*\(.*?\)", "", base)
    base = _STRENGTH_RE.sub("", base).strip()
    key = base.lower()

    # Check exact map, then first token (e.g., "Dolo 650" -> "dolo"), then SQLite medicine_catalog
    ingredients: List[str] = []
    source = "unverified_name"
    confidence = "low"

    if key in _BRAND_INGREDIENT_MAP:
        ingredients = list(_BRAND_INGREDIENT_MAP[key])
        source = "standardized_ingredient_map"
        confidence = "high"
    else:
        first_tok = key.split()[0] if key else ""
        if first_tok in _BRAND_INGREDIENT_MAP:
            ingredients = list(_BRAND_INGREDIENT_MAP[first_tok])
            source = "standardized_ingredient_map"
            confidence = "high"
        else:
            catalog = _load_catalog_lookup(db_path)
            if key in catalog:
                gen = catalog[key]
                ingredients = _BRAND_INGREDIENT_MAP.get(gen, [gen])
                source = "catalog_verified"
                confidence = "high"
            elif first_tok in catalog:
                gen = catalog[first_tok]
                ingredients = _BRAND_INGREDIENT_MAP.get(gen, [gen])
                source = "catalog_verified"
                confidence = "medium"
            elif key:
                ingredients = [key]
                source = "unverified_raw_name"
                confidence = "low"

    return {
        "input_name": raw_name,
        "normalized_name": base or cleaned,
        "extracted_strength": strength,
        "active_ingredients": ingredients,
        "source": source,
        "confidence": confidence,
    }


def analyze_medication_safety(
    medications: List[str],
    allergies: Optional[List[str]] = None,
    include_rag: bool = False,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Run deterministic normalization, duplicate-ingredient, pairwise interaction,
    and allergy cross-sensitivity checks."""
    normalized = [normalize_medication_entry(m, db_path=db_path) for m in medications if str(m or "").strip()]

    # 1. Duplicate active-ingredient detection
    ingredient_map: Dict[str, List[str]] = {}
    for med in normalized:
        for ing in med["active_ingredients"]:
            ingredient_map.setdefault(ing, []).append(med["input_name"])

    duplicate_ingredients = [
        {
            "active_ingredient": ing,
            "medications": meds,
            "severity": "moderate",
            "message": f"Multiple entries contain the same active ingredient ({ing}): {', '.join(meds)}. Duplicate therapy increases overdose or side-effect risk.",
            "source": "deterministic_ingredient_rule",
            "confidence": "high",
        }
        for ing, meds in ingredient_map.items()
        if len(meds) > 1
    ]

    # 2. Pairwise drug-drug interactions
    interactions: List[Dict[str, Any]] = []
    seen_pairs: set[Tuple[str, str]] = set()
    for i in range(len(normalized)):
        for j in range(i + 1, len(normalized)):
            m1, m2 = normalized[i], normalized[j]
            for ing1 in m1["active_ingredients"]:
                for ing2 in m2["active_ingredients"]:
                    if ing1 == ing2:
                        continue
                    pair_key = tuple(sorted((ing1, ing2)))
                    if pair_key in seen_pairs:
                        continue
                    for rule in _INTERACTION_RULES:
                        if set(rule["pair"]) == {ing1, ing2}:
                            seen_pairs.add(pair_key)
                            interactions.append({
                                "medications": [m1["input_name"], m2["input_name"]],
                                "active_ingredients": [ing1, ing2],
                                "severity": rule["severity"],
                                "summary": rule["summary"],
                                "guidance": rule["guidance"],
                                "source": rule["source"],
                                "confidence": "high" if (m1["confidence"] == "high" and m2["confidence"] == "high") else "medium",
                            })

    # 3. Allergy cross-sensitivity warnings
    allergy_warnings: List[Dict[str, Any]] = []
    clean_allergies = [str(a).strip() for a in (allergies or []) if str(a).strip()]
    for med in normalized:
        for ing in med["active_ingredients"]:
            classes = _INGREDIENT_CLASSES.get(ing, [])
            for alg in clean_allergies:
                alg_low = alg.lower()
                matched_reason = None
                if alg_low in ing or ing in alg_low:
                    matched_reason = f"Direct active-ingredient match with recorded allergy '{alg}'"
                elif any(alg_low in cls or cls in alg_low for cls in classes):
                    matched_reason = f"Drug class cross-sensitivity ({', '.join(classes)}) with recorded allergy '{alg}'"
                if matched_reason:
                    allergy_warnings.append({
                        "medication": med["input_name"],
                        "active_ingredient": ing,
                        "allergen": alg,
                        "severity": "major",
                        "message": f"{matched_reason}. Confirm safety with your prescribing clinician before taking.",
                        "source": "deterministic_allergy_rule",
                        "confidence": med["confidence"],
                    })

    rag_citations: List[Dict[str, Any]] = []
    if include_rag and (interactions or allergy_warnings or duplicate_ingredients):
        try:
            from app.services.rag import medical_knowledge_rag
            terms = [x["active_ingredient"] for x in duplicate_ingredients[:2]] + [
                " ".join(x["active_ingredients"]) for x in interactions[:2]
            ]
            if terms:
                rag_citations = medical_knowledge_rag.search(f"medication safety interaction {' '.join(terms)}", limit=3)
        except Exception:
            rag_citations = []

    return {
        "normalized_medications": normalized,
        "duplicate_ingredients": duplicate_ingredients,
        "interactions": interactions,
        "allergy_warnings": allergy_warnings,
        "rag_citations": rag_citations,
        "summary": {
            "medication_count": len(normalized),
            "duplicate_count": len(duplicate_ingredients),
            "interaction_count": len(interactions),
            "allergy_warning_count": len(allergy_warnings),
        },
        "limitations": (
            "Covers curated deterministic interaction and allergy-class rules for common medicines. "
            "Does not replace a full pharmacist or clinician medication reconciliation, and does not cover all rare herb-drug or dose-dependent interactions."
        ),
        "clinical_disclaimer": "Informational safety review only. Do not start, stop, or change prescribed doses without clinician advice.",
    }
