"""
Read-only structured medical reference lookup service backed by
`medical_knowledge/processed/medical_reference.db`.

Keeps numerical lab distributions (NHANES / ILPD), drug safety (SIDER 4.1 / FAERS 2026Q2),
generic nutrition profiles (USDA FoodData Central), WHO ICD-11 codes, and PTB-XL ECG
statement definitions numerically queryable and strictly separated from semantic RAG chunks
and patient records in `subrosa.db`.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parents[3]
REF_DB_PATH = ROOT_DIR / "medical_knowledge" / "processed" / "medical_reference.db"

_LAB_ALIAS_MAP: Dict[str, List[str]] = {
    "hemoglobin": ["hemoglobin", "hb", "haemoglobin", "cbc", "anemia", "anaemia", "hematocrit", "hct", "mcv", "mch", "rdw", "rbc", "wbc", "platelet"],
    "ferritin": ["ferritin", "iron", "anemia", "anaemia"],
    "folate": ["folate", "folic", "anemia", "anaemia"],
    "vitamin b12": ["b12", "vitamin b12", "cobalamin", "anemia", "anaemia"],
    "hba1c": ["hba1c", "a1c", "glycohemoglobin", "diabetes", "sugar", "glucose"],
    "glucose": ["glucose", "sugar", "diabetes", "fasting", "hba1c"],
    "creatinine": ["creatinine", "kidney", "renal", "ckd", "bun", "urea", "albumin", "uacr", "uric"],
    "alt": ["alt", "sgpt", "ast", "sgot", "liver", "hepatic", "bilirubin", "alp", "ggt", "albumin"],
    "tsh": ["tsh", "thyroid", "t3", "t4", "ft4", "ft3", "hypothyroid", "hyperthyroid", "tpo"],
    "cholesterol": ["cholesterol", "lipid", "hdl", "ldl", "triglyceride", "cardiovascular", "heart", "blood pressure", "systolic", "diastolic", "bp", "pulse"],
}

_STOP_WORDS = {
    "what", "is", "my", "the", "a", "an", "for", "of", "in", "on", "to", "with", "and", "or", "are",
    "can", "you", "explain", "tell", "me", "about", "side", "effect", "effects", "drug", "drugs",
    "medicine", "medicines", "medication", "medications", "tablet", "tablets", "dose", "dosage",
    "food", "foods", "nutrition", "calories", "value", "values", "level", "levels", "range", "ranges",
    "normal", "code", "codes", "icd", "mean", "means", "how", "much", "does", "have", "from", "report",
    "reports", "lab", "labs", "line", "answer", "answers", "one", "give", "good", "bad", "best", "better",
    "cold", "warm", "hot", "water", "micro", "fiber", "cloth", "cars", "car", "bike", "laptop", "arrow",
    "bow", "specs", "language", "turn", "switch", "change", "please", "thank", "thanks", "hello",
    "iron", "vitamin", "vitamins", "protein", "calorie", "fiber", "sodium", "potassium", "calcium",
    "diet", "eat", "eating", "pain", "ache", "fever", "rash", "rashes", "head", "headache", "skin",
    "chest", "back", "body", "high", "low", "very", "more", "less", "some", "many", "most", "just",
    "used", "uses", "take", "taking", "need", "want", "help", "feel", "feeling", "getting", "since",
    "yesterday", "today", "tomorrow", "days", "week", "weeks", "month", "months", "year", "years",
    "that", "this", "they", "them", "there", "here", "when", "where", "which", "while", "also",
    "was", "were", "has", "had", "been", "being", "will", "would", "could", "should", "its", "their",
    "like", "only", "make", "made", "know", "show", "find", "check", "define", "definition",
    "terminology", "classification", "summary", "summarize", "doctor", "hospital", "safe", "safety",
}

_DRUG_TYPO_ALIASES: Dict[str, str] = {
    "cetrizen": "cetirizine",
    "certrizine": "cetirizine",
    "cetrizine": "cetirizine",
    "paracetmol": "paracetamol",
    "paracetemol": "paracetamol",
    "metformine": "metformin",
    "amoxcillin": "amoxicillin",
    "ibuprofin": "ibuprofen",
    "azithromicin": "azithromycin",
    "omeprazol": "omeprazole",
    "pantaprazole": "pantoprazole",
    "atorvastin": "atorvastatin",
    "amlodipine": "amlodipine",
}

_DRUG_NAME_CACHE: set[str] | None = None
_DRUG_QUERY_MIN_LEN = 5


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(text or "").lower())).strip()


def _connect_ro() -> sqlite3.Connection | None:
    if not REF_DB_PATH.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{REF_DB_PATH.as_posix()}?mode=ro", uri=True, timeout=2.0)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception:
        return None


def _tokens(query: str) -> List[str]:
    return [t for t in _norm(query).split() if len(t) >= 3 and t not in _STOP_WORDS]


def lookup_lab_reference_stats(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    low = _norm(query)
    if not low:
        return []
    matched_terms: List[str] = []
    for key, aliases in _LAB_ALIAS_MAP.items():
        if any(re.search(rf"\b{re.escape(a)}\b", low) for a in aliases):
            matched_terms.extend([key, *aliases[:3]])
    if not matched_terms:
        return []
    conn = _connect_ro()
    if conn is None:
        return []
    try:
        rows: List[sqlite3.Row] = []
        seen = set()
        for term in dict.fromkeys(matched_terms):
            pat = f"%{term}%"
            found = conn.execute(
                """SELECT dataset_id, domain, parameter_label, unit, sample_n, p5, p25, p50, p75, p95, cycle_note
                   FROM lab_reference_stats
                   WHERE lower(parameter_label) LIKE ? OR lower(parameter_code) LIKE ?
                   LIMIT ?""",
                (pat, pat, limit),
            ).fetchall()
            for r in found:
                k = (r["dataset_id"], r["parameter_label"])
                if k not in seen:
                    seen.add(k)
                    rows.append(r)
                if len(rows) >= limit:
                    break
            if len(rows) >= limit:
                break
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()

_NUTRITION_FOOD_TRIGGER_RE = re.compile(
    r"\b(?:food|foods|eat|diet|dietary|nutrition|nutrient|nutrients|calorie|calories|kcal|"
    r"protein|carbs|carbohydrates?|fiber|fibre|sodium|potassium|calcium|folate|b12|"
    r"spinach|lentil|lentils|dal|moong|chana|egg|eggs|milk|curd|yogurt|paneer|rice|oats?|"
    r"banana|apple|orange|guava|fish|chicken|mutton|broccoli|carrot|almond|almonds|walnut|"
    r"ragi|bajra|jowar|wheat|roti|dates|jaggery|pomegranate|beetroot|soy|tofu)\b",
    re.IGNORECASE,
)

_FOOD_STOP_TOKENS = {
    "iron", "vitamin", "diet", "food", "foods", "protein", "calorie", "calories", "fiber",
    "fibre", "sodium", "potassium", "calcium", "nutrient", "nutrients", "nutrition", "good",
    "rich", "best", "source", "sources", "eat", "eating", "healthy", "high", "low", "meal",
    "meal", "meals", "carb", "carbs", "sugar", "mineral", "minerals", "micro", "cloth", "line",
    "important", "contain", "contains", "found", "list",
}

_ICD_EXPLICIT_RE = re.compile(
    r"\b(?:icd[- ]?11|icd[- ]?10|icd|classification\s+code|diagnostic\s+code|disease\s+code|medical\s+code|terminology\s+code|code\s+for)\b",
    re.IGNORECASE,
)

_ECG_EXPLICIT_RE = re.compile(
    r"\b(?:ecg|ekg|scp[- ]?ecg|scp\s+code|arrhythmia|afib|atrial\s+fibrillation|bradycardia|"
    r"tachycardia|infarction|bundle\s+branch|rbbb|lbbb|crbbb|irbbb|clbbb|ilbbb|sttc|ptb[- ]?xl|av\s+block)\b",
    re.IGNORECASE,
)


def _get_known_drugs() -> set[str]:
    """Load exact normalized drug names once from read-only medical_reference.db."""
    global _DRUG_NAME_CACHE
    if _DRUG_NAME_CACHE is not None:
        return _DRUG_NAME_CACHE
    conn = _connect_ro()
    if conn is None:
        return set()
    try:
        names: set[str] = set()
        for tbl in ("drug_safety_sider", "faers_top_signals"):
            for r in conn.execute(f"SELECT DISTINCT drug_name_norm FROM {tbl}").fetchall():
                val = str(r[0] or "").strip()
                if len(val) >= _DRUG_QUERY_MIN_LEN:
                    names.add(val)
        _DRUG_NAME_CACHE = names
        return names
    except Exception:
        return set()
    finally:
        conn.close()


def _normalized_drug_candidates(query: str) -> List[str]:
    raw_words = re.findall(r"[a-z0-9]+", _norm(query))
    known = _get_known_drugs()
    candidates: List[str] = []
    seen = set()
    for w in raw_words:
        mapped = _DRUG_TYPO_ALIASES.get(w, w)
        if mapped in _STOP_WORDS or len(mapped) < _DRUG_QUERY_MIN_LEN:
            continue
        if known:
            if mapped in known and mapped not in seen:
                seen.add(mapped)
                candidates.append(mapped)
        elif mapped in _DRUG_TYPO_ALIASES.values() and mapped not in seen:
            seen.add(mapped)
            candidates.append(mapped)
    return candidates


def lookup_drug_safety(query: str, limit: int = 3) -> List[Dict[str, Any]]:
    # Strictly exact normalized drug-name match — never prefix LIKE 'tok%' on arbitrary English words.
    candidates = _normalized_drug_candidates(query)
    if not candidates:
        return []
    conn = _connect_ro()
    if conn is None:
        return []
    try:
        out: List[Dict[str, Any]] = []
        for drug_norm in candidates[:5]:
            sider_rows = conn.execute(
                """SELECT drug_name, atc_code, side_effect, freq_desc
                   FROM drug_safety_sider
                   WHERE drug_name_norm = ?
                   LIMIT 6""",
                (drug_norm,),
            ).fetchall()
            ind_rows = conn.execute(
                """SELECT indication
                   FROM drug_indications_sider
                   WHERE drug_name_norm = ?
                   LIMIT 5""",
                (drug_norm,),
            ).fetchall()
            faers_rows = conn.execute(
                """SELECT drug_name, reaction, report_count, quarter
                   FROM faers_top_signals
                   WHERE drug_name_norm = ?
                   ORDER BY report_count DESC
                   LIMIT 4""",
                (drug_norm,),
            ).fetchall()
            if sider_rows or faers_rows or ind_rows:
                dname = (
                    sider_rows[0]["drug_name"]
                    if sider_rows
                    else (faers_rows[0]["drug_name"] if faers_rows else drug_norm.title())
                )
                out.append({
                    "drug": dname,
                    "sider_indications": [str(r["indication"]) for r in ind_rows[:4]],
                    "sider_side_effects": [
                        f"{r['side_effect']}" + (f" ({r['freq_desc']})" if r["freq_desc"] else "")
                        for r in sider_rows[:5]
                    ],
                    "faers_reports": [
                        f"{r['reaction']} ({r['report_count']} reports, {r['quarter']})"
                        for r in faers_rows[:3]
                    ],
                })
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []
    finally:
        conn.close()


def lookup_nutrition_usda(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    low = _norm(query)
    # Require real food/nutrition intent (and never treat "micro fiber cloth" as microwave/dietary fiber)
    if "microfiber" in low or "micro fiber" in low:
        return []
    if not _NUTRITION_FOOD_TRIGGER_RE.search(low):
        return []
    toks = [t for t in _tokens(query) if t not in _FOOD_STOP_TOKENS and len(t) >= 3]
    if not toks:
        return []
    conn = _connect_ro()
    if conn is None:
        return []
    try:
        rows: List[sqlite3.Row] = []
        seen = set()
        for tok in toks[:4]:
            word_re = re.compile(rf"\b{re.escape(tok)}s?\b", re.IGNORECASE)
            found = conn.execute(
                """SELECT description, description_norm, energy_kcal, protein_g, carbs_g, fiber_g, iron_mg, vitamin_b12_ug, folate_ug, vitamin_c_mg, sodium_mg
                   FROM nutrition_foods_usda
                   WHERE description_norm LIKE ?
                   LIMIT 20""",
                (f"%{tok}%",),
            ).fetchall()
            for r in found:
                if not word_re.search(r["description_norm"]):
                    continue
                if r["description"] not in seen:
                    seen.add(r["description"])
                    rows.append(r)
                if len(rows) >= limit:
                    break
            if len(rows) >= limit:
                break
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()


def lookup_icd11(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    low = _norm(query)
    if not _ICD_EXPLICIT_RE.search(low):
        return []
    toks = [t for t in _tokens(query) if len(t) >= 4]
    if not toks:
        return []
    conn = _connect_ro()
    if conn is None:
        return []
    try:
        out: List[Dict[str, Any]] = []
        seen = set()
        for tok in toks[:3]:
            word_re = re.compile(rf"\b{re.escape(tok)}\b", re.IGNORECASE)
            rows = conn.execute(
                """SELECT code, title, title_norm, chapter_no
                   FROM icd11_codes
                   WHERE (title_norm LIKE ? OR lower(code) = ?) AND code != ''
                   LIMIT 20""",
                (f"%{tok}%", tok),
            ).fetchall()
            for r in rows:
                if r["code"].lower() != tok and not word_re.search(r["title_norm"]):
                    continue
                if r["code"] not in seen:
                    seen.add(r["code"])
                    out.append(dict(r))
                if len(out) >= limit:
                    break
        return out
    except Exception:
        return []
    finally:
        conn.close()


def lookup_ecg_scp(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    low = _norm(query)
    if not _ECG_EXPLICIT_RE.search(low):
        return []
    toks = [t for t in _tokens(query) if t not in {"ecg", "ekg", "scp", "ptb", "code", "codes", "wave", "lead", "leads", "tracing"}]
    if not toks:
        return []
    conn = _connect_ro()
    if conn is None:
        return []
    try:
        out: List[Dict[str, Any]] = []
        seen = set()
        for tok in toks[:4]:
            # Widen RBBB/LBBB exact queries to include CRBBB/IRBBB/CLBBB/ILBBB variants
            if tok in ("rbbb", "lbbb"):
                rows = conn.execute(
                    """SELECT scp_code, description, diagnostic_class, record_count
                       FROM ecg_scp_codes
                       WHERE lower(scp_code) LIKE ? OR lower(description) LIKE ?
                       ORDER BY record_count DESC
                       LIMIT ?""",
                    (f"%{tok}%", f"%{tok}%", limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT scp_code, description, diagnostic_class, record_count
                       FROM ecg_scp_codes
                       WHERE lower(scp_code) = ? OR lower(description) LIKE ?
                       ORDER BY record_count DESC
                       LIMIT ?""",
                    (tok, f"%{tok}%", limit),
                ).fetchall()
            for r in rows:
                if r["scp_code"] not in seen:
                    seen.add(r["scp_code"])
                    out.append(dict(r))
                if len(out) >= limit:
                    break
        return out
    except Exception:
        return []
    finally:
        conn.close()


def build_structured_reference_bundle(query: str, max_chars: int = 950) -> Dict[str, Any]:
    """Return formatted numeric/structured context plus source attribution entries."""
    parts: List[str] = []
    sources: List[Dict[str, Any]] = []

    labs = lookup_lab_reference_stats(query, limit=4)
    if labs:
        lab_str = "; ".join(
            f"{r['parameter_label']} {r['unit']} (n={r['sample_n']}, median={r['p50']}, p5-p95={r['p5']}-{r['p95']}, {r['cycle_note']})"
            for r in labs
        )
        parts.append(f"Population Lab Distributions (research stats, NOT diagnostic cutoffs): {lab_str}")
        sources.append({
            "source_id": "refdb-nhanes-stats",
            "file_name": "CDC NHANES Population Lab Reference",
            "author_org": "CDC / NCHS",
            "approval_status": "approved",
            "chunk_index": 0,
            "snippet": lab_str[:180],
            "score": 1.0,
            "provenance": "evidence_supported",
        })

    drugs = lookup_drug_safety(query, limit=2)
    if drugs:
        for d in drugs:
            seg = f"Drug '{d['drug']}'"
            if d.get("sider_indications"):
                seg += f" [SIDER 4.1 indications: {', '.join(d['sider_indications'])}]"
            if d["sider_side_effects"]:
                seg += f" [SIDER 4.1 label ADRs: {', '.join(d['sider_side_effects'])}]"
            if d["faers_reports"]:
                seg += f" [FDA FAERS spontaneous reports—no causality proven: {', '.join(d['faers_reports'])}]"
            parts.append(seg)
        sources.append({
            "source_id": "refdb-drug-safety",
            "file_name": "SIDER 4.1 / FDA FAERS 2026Q2 Drug Safety DB",
            "author_org": "EMBL SIDER & US FDA FAERS",
            "approval_status": "approved",
            "chunk_index": 0,
            "snippet": parts[-1][:180],
            "score": 1.0,
            "provenance": "evidence_supported",
        })

    foods = lookup_nutrition_usda(query, limit=3)
    if foods:
        f_str = "; ".join(
            f"{r['description']} per 100g: {r['energy_kcal']} kcal, P={r['protein_g']}g, Fe={r['iron_mg']}mg, Fib={r['fiber_g']}g, Na={r['sodium_mg']}mg"
            for r in foods
        )
        parts.append(f"USDA FoodData Central Nutrition: {f_str}")
        sources.append({
            "source_id": "refdb-usda-fdc",
            "file_name": "USDA FoodData Central",
            "author_org": "U.S. Department of Agriculture",
            "approval_status": "approved",
            "chunk_index": 0,
            "snippet": f_str[:180],
            "score": 1.0,
            "provenance": "evidence_supported",
        })

    icd = lookup_icd11(query, limit=3)
    if icd:
        icd_str = "; ".join(f"{r['code']} {r['title']}" for r in icd)
        parts.append(f"WHO ICD-11 (2026-01): {icd_str}")
        sources.append({
            "source_id": "refdb-icd11",
            "file_name": "WHO ICD-11 MMS (2026-01)",
            "author_org": "World Health Organization",
            "approval_status": "approved",
            "chunk_index": 0,
            "snippet": icd_str[:180],
            "score": 1.0,
            "provenance": "evidence_supported",
        })

    ecg = lookup_ecg_scp(query, limit=3)
    if ecg:
        ecg_str = "; ".join(f"{r['scp_code']}={r['description']} (n={r['record_count']})" for r in ecg)
        parts.append(f"PTB-XL ECG SCP Codes: {ecg_str}")
        sources.append({
            "source_id": "refdb-ptbxl-scp",
            "file_name": "PTB-XL ECG SCP Glossary (v1.0.3)",
            "author_org": "PhysioNet / PTB-XL",
            "approval_status": "approved",
            "chunk_index": 0,
            "snippet": ecg_str[:180],
            "score": 1.0,
            "provenance": "evidence_supported",
        })

    if not parts:
        return {"text": "", "sources": []}
    joined = "\n".join(f"- {p}" for p in parts)
    return {"text": joined[:max_chars], "sources": sources}


def build_structured_reference_context(query: str, max_chars: int = 950) -> str:
    """Return a compact, source-attributed numeric/structured snippet only when relevant."""
    return str(build_structured_reference_bundle(query, max_chars=max_chars)["text"])
