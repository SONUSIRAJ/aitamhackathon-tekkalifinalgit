"""
Process validated medical datasets in medical_knowledge/extracted/ into:
  1. Structured SQLite reference database: medical_knowledge/processed/medical_reference.db
     (separate from subrosa.db so patient data and unit-test resets never touch reference data;
      all numeric lab ranges, drug profiles, nutrition values, ICD-11 codes, and ECG stats
      remain strictly structured and numerically queryable).
  2. Curated semantic knowledge documents: medical_knowledge/processed/qdrant_knowledge_docs.jsonl
     (high-signal clinical guideline excerpts and concise dataset statistical summaries —
      never dumping raw dataset rows into Qdrant!).

Run with --index-qdrant to also index the curated chunks into Inochi's existing
`aditya_medical_knowledge` Qdrant collection and register sources in `subrosa.db`.
(Stop the running FastAPI server first if using local on-disk Qdrant to avoid lock contention.)
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd

MK_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = MK_ROOT.parent
EXT_ROOT = MK_ROOT / "extracted"
PROC_ROOT = MK_ROOT / "processed"
META_ROOT = MK_ROOT / "metadata"
REF_DB_PATH = PROC_ROOT / "medical_reference.db"
QDRANT_JSONL_PATH = PROC_ROOT / "qdrant_knowledge_docs.jsonl"

REGISTRY_PATH = META_ROOT / "dataset_registry.json"
STATUS_PATH = META_ROOT / "dataset_status.json"

# NHANES variable -> (domain, human label, unit, cycle note)
NHANES_PARAMS: Dict[str, List[Tuple[str, str, str, str, str]]] = {
    "CBC_L.xpt": [
        ("anaemia", "LBXHGB", "Hemoglobin (Hb)", "g/dL", "NHANES 2021-2023"),
        ("anaemia", "LBXHCT", "Hematocrit (Hct)", "%", "NHANES 2021-2023"),
        ("anaemia", "LBXRBCSI", "Red Blood Cell Count (RBC)", "million cells/uL", "NHANES 2021-2023"),
        ("anaemia", "LBXMCVSI", "Mean Cell Volume (MCV)", "fL", "NHANES 2021-2023"),
        ("anaemia", "LBXMCHSI", "Mean Cell Hemoglobin (MCH)", "pg", "NHANES 2021-2023"),
        ("anaemia", "LBXMC", "MCHC", "g/dL", "NHANES 2021-2023"),
        ("anaemia", "LBXRDW", "Red Cell Distribution Width (RDW)", "%", "NHANES 2021-2023"),
        ("anaemia", "LBXWBCSI", "White Blood Cell Count (WBC)", "1000 cells/uL", "NHANES 2021-2023"),
        ("anaemia", "LBXPLTSI", "Platelet Count", "1000 cells/uL", "NHANES 2021-2023"),
    ],
    "FERTIN_L.xpt": [
        ("anaemia", "LBXFER", "Serum Ferritin", "ng/mL", "NHANES 2021-2023"),
    ],
    "FOLATE_L.xpt": [
        ("anaemia", "LBDRFO", "RBC Folate", "ng/mL", "NHANES 2021-2023"),
    ],
    "FOLFMS_L.xpt": [
        ("anaemia", "LBDFOT", "Total Serum Folate", "ng/mL", "NHANES 2021-2023"),
    ],
    "VITB12_H.xpt": [
        ("anaemia", "LBDB12", "Vitamin B12", "pg/mL", "NHANES 2013-2014"),
    ],
    "GHB_L.xpt": [
        ("diabetes", "LBXGH", "Glycohemoglobin (HbA1c)", "%", "NHANES 2021-2023"),
    ],
    "GLU_L.xpt": [
        ("diabetes", "LBXGLU", "Fasting Plasma Glucose", "mg/dL", "NHANES 2021-2023"),
    ],
    "ALB_CR_L.xpt": [
        ("kidney", "URXUMA", "Urine Albumin", "ug/mL", "NHANES 2021-2023"),
        ("kidney", "URXUCR", "Urine Creatinine", "mg/dL", "NHANES 2021-2023"),
        ("kidney", "URDACT", "Urine Albumin-to-Creatinine Ratio (uACR)", "mg/g", "NHANES 2021-2023"),
    ],
    "BIOPRO_J.xpt": [
        ("kidney", "LBXSCR", "Serum Creatinine", "mg/dL", "NHANES 2017-2018"),
        ("kidney", "LBXSBU", "Blood Urea Nitrogen (BUN)", "mg/dL", "NHANES 2017-2018"),
        ("kidney", "LBXSUA", "Uric Acid", "mg/dL", "NHANES 2017-2018"),
        ("kidney", "LBXSKSI", "Serum Potassium", "mmol/L", "NHANES 2017-2018"),
        ("kidney", "LBXSNASI", "Serum Sodium", "mmol/L", "NHANES 2017-2018"),
        ("liver", "LBXSATSI", "ALT (SGPT)", "U/L", "NHANES 2017-2018"),
        ("liver", "LBXSASSI", "AST (SGOT)", "U/L", "NHANES 2017-2018"),
        ("liver", "LBXSAPSI", "Alkaline Phosphatase (ALP)", "U/L", "NHANES 2017-2018"),
        ("liver", "LBXSGTSI", "GGT", "U/L", "NHANES 2017-2018"),
        ("liver", "LBXSTB", "Total Bilirubin", "mg/dL", "NHANES 2017-2018"),
        ("liver", "LBXSAL", "Serum Albumin", "g/dL", "NHANES 2017-2018"),
        ("liver", "LBXSTP", "Total Protein", "g/dL", "NHANES 2017-2018"),
    ],
    "BIOPRO_L.xpt": [
        ("kidney", "LBXSCR", "Serum Creatinine", "mg/dL", "NHANES 2021-2023"),
        ("kidney", "LBXSBU", "Blood Urea Nitrogen (BUN)", "mg/dL", "NHANES 2021-2023"),
        ("liver", "LBXSATSI", "ALT (SGPT)", "U/L", "NHANES 2021-2023"),
        ("liver", "LBXSASSI", "AST (SGOT)", "U/L", "NHANES 2021-2023"),
        ("liver", "LBXSAPSI", "Alkaline Phosphatase (ALP)", "U/L", "NHANES 2021-2023"),
        ("liver", "LBXSGTSI", "GGT", "U/L", "NHANES 2021-2023"),
        ("liver", "LBXSTB", "Total Bilirubin", "mg/dL", "NHANES 2021-2023"),
        ("liver", "LBXSAL", "Serum Albumin", "g/dL", "NHANES 2021-2023"),
    ],
    "THYROD_G.xpt": [
        ("thyroid", "LBXTSH1", "TSH", "mIU/L", "NHANES 2011-2012"),
        ("thyroid", "LBXTT4", "Total T4", "ug/dL", "NHANES 2011-2012"),
        ("thyroid", "LBXT4F", "Free T4", "ng/dL", "NHANES 2011-2012"),
        ("thyroid", "LBXTT3", "Total T3", "ng/dL", "NHANES 2011-2012"),
        ("thyroid", "LBXT3F", "Free T3", "pg/mL", "NHANES 2011-2012"),
        ("thyroid", "LBXTGN", "Thyroglobulin", "ng/mL", "NHANES 2011-2012"),
        ("thyroid", "LBXTPO", "TPO Antibodies", "IU/mL", "NHANES 2011-2012"),
    ],
    "BPXO_L.xpt": [
        ("cardiovascular", "BPXOSY1", "Systolic Blood Pressure", "mmHg", "NHANES 2021-2023"),
        ("cardiovascular", "BPXODI1", "Diastolic Blood Pressure", "mmHg", "NHANES 2021-2023"),
        ("cardiovascular", "BPXOPLS1", "Resting Pulse Rate", "BPM", "NHANES 2021-2023"),
    ],
    "TCHOL_L.xpt": [
        ("cardiovascular", "LBXTC", "Total Cholesterol", "mg/dL", "NHANES 2021-2023"),
    ],
    "HDL_L.xpt": [
        ("cardiovascular", "LBDHDD", "HDL Cholesterol", "mg/dL", "NHANES 2021-2023"),
    ],
    "TRIGLY_L.xpt": [
        ("cardiovascular", "LBXTR", "Triglycerides", "mg/dL", "NHANES 2021-2023"),
        ("cardiovascular", "LBDLDL", "LDL Cholesterol (Friedewald)", "mg/dL", "NHANES 2021-2023"),
    ],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(text or "").lower())).strip()


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS dataset_provenance (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            categories TEXT NOT NULL,
            version TEXT,
            license TEXT,
            population TEXT,
            limitations TEXT,
            processed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS lab_reference_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset_id TEXT NOT NULL,
            domain TEXT NOT NULL,
            parameter_code TEXT NOT NULL,
            parameter_label TEXT NOT NULL,
            unit TEXT,
            sample_n INTEGER NOT NULL,
            missing_pct REAL NOT NULL,
            mean_val REAL,
            std_val REAL,
            p5 REAL,
            p25 REAL,
            p50 REAL,
            p75 REAL,
            p95 REAL,
            cycle_note TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_lab_domain ON lab_reference_stats(domain);
        CREATE INDEX IF NOT EXISTS idx_lab_label ON lab_reference_stats(parameter_label);

        CREATE TABLE IF NOT EXISTS drug_safety_sider (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stitch_id TEXT,
            drug_name TEXT NOT NULL,
            drug_name_norm TEXT NOT NULL,
            atc_code TEXT,
            side_effect TEXT NOT NULL,
            freq_desc TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_sider_drug ON drug_safety_sider(drug_name_norm);

        CREATE TABLE IF NOT EXISTS drug_indications_sider (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stitch_id TEXT,
            drug_name TEXT NOT NULL,
            drug_name_norm TEXT NOT NULL,
            indication TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sider_ind_drug ON drug_indications_sider(drug_name_norm);

        CREATE TABLE IF NOT EXISTS faers_top_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drug_name TEXT NOT NULL,
            drug_name_norm TEXT NOT NULL,
            reaction TEXT NOT NULL,
            report_count INTEGER NOT NULL,
            quarter TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_faers_drug ON faers_top_signals(drug_name_norm);

        CREATE TABLE IF NOT EXISTS nutrition_foods_usda (
            fdc_id INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            description_norm TEXT NOT NULL,
            data_type TEXT,
            energy_kcal REAL,
            protein_g REAL,
            fat_g REAL,
            carbs_g REAL,
            fiber_g REAL,
            iron_mg REAL,
            calcium_mg REAL,
            sodium_mg REAL,
            potassium_mg REAL,
            vitamin_b12_ug REAL,
            folate_ug REAL,
            vitamin_c_mg REAL,
            vitamin_d_ug REAL
        );
        CREATE INDEX IF NOT EXISTS idx_usda_desc ON nutrition_foods_usda(description_norm);

        CREATE TABLE IF NOT EXISTS icd11_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT,
            title TEXT NOT NULL,
            title_norm TEXT NOT NULL,
            chapter_no TEXT,
            class_kind TEXT,
            depth_in_kind INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_icd11_code ON icd11_codes(code);
        CREATE INDEX IF NOT EXISTS idx_icd11_title ON icd11_codes(title_norm);

        CREATE TABLE IF NOT EXISTS ecg_scp_codes (
            scp_code TEXT PRIMARY KEY,
            description TEXT NOT NULL,
            diagnostic_class TEXT,
            diagnostic_subclass TEXT,
            statement_category TEXT,
            record_count INTEGER DEFAULT 0
        );
        """
    )
    for tbl in (
        "lab_reference_stats",
        "drug_safety_sider",
        "drug_indications_sider",
        "faers_top_signals",
        "nutrition_foods_usda",
        "icd11_codes",
        "ecg_scp_codes",
    ):
        conn.execute(f"DELETE FROM {tbl}")
    conn.commit()


def _stats_row(dataset_id: str, domain: str, code: str, label: str, unit: str, series: pd.Series, cycle_note: str) -> Optional[Tuple[Any, ...]]:
    total = len(series)
    if total == 0:
        return None
    num = pd.to_numeric(series, errors="coerce")
    valid = num.dropna()
    if len(valid) < 10:
        return None
    missing_pct = round(float((total - len(valid)) / total * 100.0), 1)
    q = valid.quantile([0.05, 0.25, 0.50, 0.75, 0.95])
    return (
        dataset_id, domain, code, label, unit, int(len(valid)), missing_pct,
        round(float(valid.mean()), 3), round(float(valid.std()), 3),
        round(float(q.loc[0.05]), 3), round(float(q.loc[0.25]), 3),
        round(float(q.loc[0.50]), 3), round(float(q.loc[0.75]), 3), round(float(q.loc[0.95]), 3),
        cycle_note,
    )


def process_nhanes(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> int:
    nh_dir = EXT_ROOT / "anaemia" / "nhanes_core"
    if not nh_dir.exists():
        return 0
    rows_to_insert: List[Tuple[Any, ...]] = []
    by_domain: Dict[str, List[str]] = {}
    for fname, specs in NHANES_PARAMS.items():
        path = nh_dir / fname
        if not path.exists():
            continue
        try:
            df = pd.read_sas(path, format="xport")
        except Exception as exc:
            print(f"  NHANES skip {fname}: {exc}", flush=True)
            continue
        cols_upper = {c.upper(): c for c in df.columns}
        for domain, col, label, unit, note in specs:
            actual = cols_upper.get(col.upper())
            if not actual:
                continue
            r = _stats_row("nhanes_core", domain, col, label, unit, df[actual], note)
            if r:
                rows_to_insert.append(r)
                by_domain.setdefault(domain, []).append(
                    f"{label} ({unit}, n={r[5]}, median={r[11]}, IQR {r[10]}-{r[12]}, p5-p95 {r[9]}-{r[13]}; {note})"
                )

    if rows_to_insert:
        conn.executemany(
            """INSERT INTO lab_reference_stats
               (dataset_id, domain, parameter_code, parameter_label, unit, sample_n, missing_pct,
                mean_val, std_val, p5, p25, p50, p75, p95, cycle_note)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            rows_to_insert,
        )
        conn.commit()
    for domain, lines in by_domain.items():
        docs.append({
            "source_id": f"mk-nhanes-{domain}",
            "title": f"CDC NHANES Population Reference Distributions — {domain.title()}",
            "author_org": "CDC / National Center for Health Statistics (NHANES)",
            "source_url": "https://wwwn.cdc.gov/nchs/nhanes/default.aspx",
            "medical_topic": domain,
            "jurisdiction": "United States (reference cohort; compare with local/ICMR ranges)",
            "evidence_type": "population_survey_statistics",
            "text": (
                f"Official CDC NHANES cross-sectional population statistics for {domain} markers "
                "(descriptive cohort distributions, NOT diagnostic cutoffs; U.S. population): "
                + "; ".join(lines) + "."
            ),
        })
    print(f"  NHANES: {len(rows_to_insert)} lab parameter distributions computed", flush=True)
    return len(rows_to_insert)


def process_uci_tabular(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    # ILPD (Indian Liver Patient Dataset)
    ilpd_dir = EXT_ROOT / "liver" / "uci_ilpd"
    if ilpd_dir.exists():
        csvs = sorted(ilpd_dir.rglob("*.csv"))
        if csvs:
            try:
                cols = ["age", "gender", "total_bilirubin", "direct_bilirubin", "alk_phosphotase",
                        "alamine_aminotransferase", "aspartate_aminotransferase", "total_proteins",
                        "albumin", "ag_ratio", "selector"]
                df = pd.read_csv(csvs[0], header=None, names=cols)
                specs = [
                    ("total_bilirubin", "ILPD Total Bilirubin", "mg/dL"),
                    ("direct_bilirubin", "ILPD Direct Bilirubin", "mg/dL"),
                    ("alk_phosphotase", "ILPD Alkaline Phosphatase", "IU/L"),
                    ("alamine_aminotransferase", "ILPD ALT (SGPT)", "IU/L"),
                    ("aspartate_aminotransferase", "ILPD AST (SGOT)", "IU/L"),
                    ("albumin", "ILPD Albumin", "g/dL"),
                ]
                ins = []
                for c, lbl, u in specs:
                    r = _stats_row("uci_ilpd", "liver", c, lbl, u, df[c], "UCI ILPD (Andhra Pradesh, India; n=583)")
                    if r:
                        ins.append(r)
                conn.executemany(
                    "INSERT INTO lab_reference_stats (dataset_id,domain,parameter_code,parameter_label,unit,sample_n,missing_pct,mean_val,std_val,p5,p25,p50,p75,p95,cycle_note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    ins,
                )
                conn.commit()
                docs.append({
                    "source_id": "mk-uci-ilpd",
                    "title": "Indian Liver Patient Dataset (ILPD) Cohort Summary",
                    "author_org": "UCI Machine Learning Repository #225",
                    "source_url": "https://archive.ics.uci.edu/dataset/225/ilpd+(indian+liver+patient+dataset)",
                    "medical_topic": "liver",
                    "jurisdiction": "India (Andhra Pradesh)",
                    "evidence_type": "research_dataset_summary",
                    "text": (
                        f"ILPD contains {len(df)} records from North East Andhra Pradesh, India (binary liver-patient vs non-liver-patient screening cohort; ~76% male). "
                        "Measured markers include total/direct bilirubin, alkaline phosphatase, ALT, AST, total proteins, albumin, and A/G ratio. "
                        "Limitation: small skewed clinical cohort; descriptive research data only, not a diagnostic model."
                    ),
                })
                print(f"  ILPD: {len(df)} rows summarized", flush=True)
            except Exception as exc:
                print(f"  ILPD err: {exc}", flush=True)

    # Diabetes 130-US Hospitals
    dm_dir = EXT_ROOT / "diabetes" / "diabetes_130_us"
    if dm_dir.exists():
        csvs = sorted(dm_dir.rglob("diabetic_data.csv"))
        if csvs:
            try:
                df = pd.read_csv(csvs[0], low_memory=False)
                a1c_vals = df["A1Cresult"].value_counts(dropna=False).head(5).to_dict() if "A1Cresult" in df.columns else {}
                docs.append({
                    "source_id": "mk-diabetes-130-us",
                    "title": "Diabetes 130-US Hospitals (1999-2008) Cohort Overview",
                    "author_org": "UCI Machine Learning Repository #296",
                    "source_url": "https://archive.ics.uci.edu/dataset/296/diabetes+130-us+hospitals+for+years+1999-2008",
                    "medical_topic": "diabetes",
                    "jurisdiction": "United States",
                    "evidence_type": "research_dataset_summary",
                    "text": (
                        f"Historical inpatient dataset with {len(df):,} diabetes hospital encounters (1999-2008, 130 US hospitals, {df.shape[1]} attributes). "
                        f"HbA1c category distribution: {a1c_vals}. Note: reflects inpatient readmissions from 1999-2008 before modern SGLT2i/GLP-1RA therapy; "
                        "do not generalize directly to contemporary outpatient diabetes management."
                    ),
                })
                print(f"  Diabetes 130-US: {len(df):,} rows summarized", flush=True)
            except Exception as exc:
                print(f"  Diabetes 130 err: {exc}", flush=True)

    # UCI Heart Disease, CKD, Thyroid summary docs
    for ds_id, cat, topic, desc in [
        ("uci_heart_disease", "cardiovascular", "cardiovascular", "UCI Heart Disease (#45): Cleveland, Hungarian, Switzerland, and VA Long Beach angiographic cohorts (age, sex, chest pain type, resting BP, serum cholesterol, fasting glucose, resting ECG, max HR, exercise angina). Small 1988 clinical cohort; research reference only."),
        ("uci_ckd", "kidney", "kidney", "UCI Chronic Kidney Disease (#336): 400 patient records from Tamil Nadu, India (2015) with specific gravity, albumin, sugar, blood glucose, blood urea, serum creatinine, sodium, potassium, hemoglobin, PCV, WBC, RBC, hypertension, diabetes. Small cohort with missing values; not for clinical diagnosis."),
        ("uci_thyroid", "thyroid", "thyroid", "UCI Thyroid Disease (#102): Garvan Institute (1987) thyroid screening cohorts measuring TSH, T3, TT4, T4U, FTI alongside hypothyroid/hyperthyroid/sick labels. Historical 1987 assays; compare with modern lab reference ranges."),
    ]:
        if (EXT_ROOT / cat / ds_id).exists():
            docs.append({
                "source_id": f"mk-{ds_id}",
                "title": f"{ds_id.replace('_', ' ').title()} Cohort Metadata & Limitations",
                "author_org": "UCI Machine Learning Repository",
                "source_url": f"https://archive.ics.uci.edu/",
                "medical_topic": topic,
                "jurisdiction": "International / Research Cohort",
                "evidence_type": "research_dataset_summary",
                "text": desc,
            })


def process_ptb_xl(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    ptb_dir = EXT_ROOT / "cardiovascular" / "ptb_xl"
    scp_path = ptb_dir / "scp_statements.csv"
    db_path = ptb_dir / "ptbxl_database.csv"
    if not scp_path.exists():
        return
    try:
        scp_df = pd.read_csv(scp_path, index_col=0)
        counts: Counter[str] = Counter()
        n_records = 0
        if db_path.exists():
            meta_df = pd.read_csv(db_path, usecols=["scp_codes"])
            n_records = len(meta_df)
            for raw in meta_df["scp_codes"].dropna():
                try:
                    parsed = ast.literal_eval(str(raw))
                    if isinstance(parsed, dict):
                        for k in parsed.keys():
                            counts[str(k)] += 1
                except Exception:
                    continue
        ins = []
        glossary_parts = []
        for code, row in scp_df.iterrows():
            c_str = str(code).strip()
            desc = str(row.get("description") or "").strip()
            dcls = str(row.get("diagnostic_class") or "") if pd.notna(row.get("diagnostic_class")) else ""
            dsub = str(row.get("diagnostic_subclass") or "") if pd.notna(row.get("diagnostic_subclass")) else ""
            cat = str(row.get("Statement Category") or "") if pd.notna(row.get("Statement Category")) else ""
            rc = int(counts.get(c_str, 0))
            ins.append((c_str, desc, dcls, dsub, cat, rc))
            if desc:
                glossary_parts.append(f"{c_str} ({dcls or 'ECG'}): {desc} [n={rc}]")
        conn.executemany(
            "INSERT INTO ecg_scp_codes (scp_code, description, diagnostic_class, diagnostic_subclass, statement_category, record_count) VALUES (?,?,?,?,?,?)",
            ins,
        )
        conn.commit()
        docs.append({
            "source_id": "mk-ptb-xl-ecg-glossary",
            "title": "PTB-XL 12-Lead ECG Diagnostic Statements Glossary (v1.0.3)",
            "author_org": "PhysioNet / PTB-XL (Wagner et al., CC BY 4.0)",
            "source_url": "https://physionet.org/content/ptb-xl/1.0.3/",
            "medical_topic": "cardiovascular_ecg",
            "jurisdiction": "International (Germany clinical ECG cohort)",
            "evidence_type": "clinical_dataset_glossary",
            "text": (
                f"PTB-XL v1.0.3 ({n_records:,} clinical 12-lead ECGs) SCP-ECG diagnostic statement definitions: "
                + "; ".join(glossary_parts[:40])
                + ". Educational/terminology reference only; ECG interpretation requires a qualified clinician."
            ),
        })
        print(f"  PTB-XL: {len(ins)} SCP codes across {n_records:,} ECG metadata records", flush=True)
    except Exception as exc:
        print(f"  PTB-XL err: {exc}", flush=True)


def process_sider(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    s_dir = EXT_ROOT / "medicines" / "sider"
    names_path = s_dir / "drug_names.tsv"
    se_path = s_dir / "meddra_all_se.tsv"
    ind_path = s_dir / "meddra_all_indications.tsv"
    atc_path = s_dir / "drug_atc.tsv"
    if not names_path.exists() or not se_path.exists():
        return
    try:
        names_df = pd.read_csv(names_path, sep="\t", header=None, names=["stitch_flat", "drug_name"])
        stitch_to_name = dict(zip(names_df["stitch_flat"].astype(str), names_df["drug_name"].astype(str)))

        stitch_to_atc: Dict[str, str] = {}
        if atc_path.exists():
            atc_df = pd.read_csv(atc_path, sep="\t", header=None, names=["stitch_flat", "atc"])
            for s, a in zip(atc_df["stitch_flat"].astype(str), atc_df["atc"].astype(str)):
                stitch_to_atc.setdefault(s, a)

        freq_map: Dict[Tuple[str, str], str] = {}
        freq_path = s_dir / "meddra_freq.tsv"
        if freq_path.exists():
            fdf = pd.read_csv(freq_path, sep="\t", header=None, low_memory=False)
            if fdf.shape[1] >= 10:
                for row in fdf.itertuples(index=False):
                    sf = str(row[0])
                    pt_name = str(row[9]).strip()
                    fdesc = str(row[4]).strip()
                    if pt_name and fdesc and fdesc != "nan":
                        freq_map.setdefault((sf, pt_name.lower()), fdesc)

        se_df = pd.read_csv(se_path, sep="\t", header=None, low_memory=False)
        # Cols: 0=stitch_flat, 1=stitch_stereo, 2=umls_label, 3=meddra_type (LLT/PT), 4=umls_meddra, 5=side_effect_name
        se_pt = se_df[se_df[3].astype(str) == "PT"]
        seen_se = set()
        ins_se = []
        for row in se_pt.itertuples(index=False):
            sf = str(row[0])
            dname = stitch_to_name.get(sf, "")
            se_name = str(row[5]).strip()
            if not dname or not se_name or se_name == "nan":
                continue
            dnorm = norm_key(dname)
            key = (dnorm, se_name.lower())
            if key in seen_se:
                continue
            seen_se.add(key)
            ins_se.append((sf, dname, dnorm, stitch_to_atc.get(sf, ""), se_name, freq_map.get((sf, se_name.lower()), "")))
        conn.executemany(
            "INSERT INTO drug_safety_sider (stitch_id, drug_name, drug_name_norm, atc_code, side_effect, freq_desc) VALUES (?,?,?,?,?,?)",
            ins_se,
        )

        ins_ind = []
        if ind_path.exists():
            idf = pd.read_csv(ind_path, sep="\t", header=None, low_memory=False)
            if idf.shape[1] >= 7:
                # Cols: 0=stitch_flat, 1=umls_cui, 2=method, 3=concept_name, 4=meddra_type (LLT/PT), 5=umls_meddra, 6=indication_name
                # Only keep NLP_indication (exclude NLP_precondition & text_mention warnings like "Coma"/"Lactic acidosis").
                ipt = idf[(idf[2].astype(str) == "NLP_indication") & (idf[4].astype(str) == "PT")]
                seen_ind = set()
                for row in ipt.itertuples(index=False):
                    sf = str(row[0])
                    dname = stitch_to_name.get(sf, "")
                    ind_name = str(row[6]).strip()
                    if not dname or not ind_name or ind_name == "nan":
                        continue
                    dnorm = norm_key(dname)
                    if (dnorm, ind_name.lower()) in seen_ind:
                        continue
                    seen_ind.add((dnorm, ind_name.lower()))
                    ins_ind.append((sf, dname, dnorm, ind_name))
                conn.executemany(
                    "INSERT INTO drug_indications_sider (stitch_id, drug_name, drug_name_norm, indication) VALUES (?,?,?,?)",
                    ins_ind,
                )
        conn.commit()
        docs.append({
            "source_id": "mk-sider-overview",
            "title": "SIDER 4.1 Drug Side Effects & Indications Reference",
            "author_org": "EMBL / Kuhn et al. (SIDER 4.1, CC BY-NC-SA 4.0)",
            "source_url": "https://sideeffects.embl.de/download/",
            "medical_topic": "medicines_safety",
            "jurisdiction": "International (marketed drug labels up to 2015)",
            "evidence_type": "structured_drug_database",
            "text": (
                f"SIDER 4.1 structured database indexed in Inochi SQLite ({len(stitch_to_name):,} drugs, "
                f"{len(ins_se):,} unique drug–adverse-reaction pairs, {len(ins_ind):,} indications). "
                "Limitation: released 2015; newer drugs are not included and label frequencies do not predict individual risk."
            ),
        })
        print(f"  SIDER: {len(ins_se):,} unique ADR pairs, {len(ins_ind):,} indications", flush=True)
    except Exception as exc:
        print(f"  SIDER err: {exc}", flush=True)


def process_faers(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    f_dir = EXT_ROOT / "medicines" / "fda_faers"
    if not f_dir.exists():
        return
    drug_files = sorted(f_dir.rglob("DRUG*.txt"))
    reac_files = sorted(f_dir.rglob("REAC*.txt"))
    if not drug_files or not reac_files:
        return
    try:
        # Read primary suspect drugs (role_cod == 'PS') and top reactions, bounded for speed/memory
        d_df = pd.read_csv(drug_files[0], sep="$", usecols=["primaryid", "role_cod", "drugname"], nrows=400000, low_memory=False, encoding="latin-1", on_bad_lines="skip")
        d_df = d_df[d_df["role_cod"].astype(str).str.upper() == "PS"].dropna(subset=["primaryid", "drugname"])
        d_df["drug_norm"] = d_df["drugname"].astype(str).str.strip().str.lower().str.slice(0, 48)
        top_drugs = set(d_df["drug_norm"].value_counts().head(250).index)
        d_df = d_df[d_df["drug_norm"].isin(top_drugs)].drop_duplicates(subset=["primaryid", "drug_norm"])

        r_df = pd.read_csv(reac_files[0], sep="$", usecols=["primaryid", "pt"], nrows=500000, low_memory=False, encoding="latin-1", on_bad_lines="skip")
        r_df = r_df.dropna(subset=["primaryid", "pt"])
        merged = d_df[["primaryid", "drug_norm"]].merge(r_df, on="primaryid", how="inner")
        pair_counts = merged.groupby(["drug_norm", "pt"]).size().reset_index(name="report_count")
        pair_counts = pair_counts.sort_values(["drug_norm", "report_count"], ascending=[True, False])
        top_pairs = pair_counts.groupby("drug_norm").head(8)

        ins = [
            (r.drug_norm.title(), norm_key(r.drug_norm), str(r.pt).strip(), int(r.report_count), "2026Q2")
            for r in top_pairs.itertuples(index=False)
            if int(r.report_count) >= 3
        ]
        conn.executemany(
            "INSERT INTO faers_top_signals (drug_name, drug_name_norm, reaction, report_count, quarter) VALUES (?,?,?,?,?)",
            ins,
        )
        conn.commit()
        docs.append({
            "source_id": "mk-fda-faers-2026q2",
            "title": "FDA FAERS 2026Q2 Post-Marketing Reporting Signals Summary",
            "author_org": "U.S. Food and Drug Administration (FAERS)",
            "source_url": "https://fis.fda.gov/extensions/FPD-QDE-FAERS/FPD-QDE-FAERS.html",
            "medical_topic": "medicines_safety",
            "jurisdiction": "United States (spontaneous adverse event reports)",
            "evidence_type": "pharmacovigilance_summary",
            "text": (
                f"Aggregated top primary-suspect drug–reaction report counts from FDA FAERS 2026Q2 sample ({len(ins):,} pairs across top 250 reported drugs). "
                "CRITICAL LIMITATION: FAERS contains spontaneous, unverified reports with duplicate/reporting biases; report counts DO NOT establish causality or risk rate."
            ),
        })
        print(f"  FAERS 2026Q2: {len(ins):,} aggregated drug-reaction pairs indexed", flush=True)
    except Exception as exc:
        print(f"  FAERS err: {exc}", flush=True)


def process_usda(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    u_dir = EXT_ROOT / "nutrition" / "usda_fdc"
    if not u_dir.exists():
        return
    # Nutrient IDs in USDA FoodData Central CSVs
    nid_map = {
        1008: "energy_kcal",
        1003: "protein_g",
        1004: "fat_g",
        1005: "carbs_g",
        1079: "fiber_g",
        1089: "iron_mg",
        1087: "calcium_mg",
        1093: "sodium_mg",
        1092: "potassium_mg",
        1178: "vitamin_b12_ug",
        1177: "folate_ug",
        1162: "vitamin_c_mg",
        1114: "vitamin_d_ug",
    }
    total_foods = 0
    seen_fdc: set[int] = set()
    for food_csv in sorted(u_dir.rglob("food.csv")):
        fn_csv = food_csv.parent / "food_nutrient.csv"
        if not fn_csv.exists():
            continue
        try:
            foods = pd.read_csv(food_csv, usecols=["fdc_id", "description", "data_type"], low_memory=False)
            foods = foods[foods["data_type"].isin(["sr_legacy_food", "foundation_food"])].dropna(subset=["fdc_id", "description"])
            f_ids = set(foods["fdc_id"].astype(int))
            fn = pd.read_csv(fn_csv, usecols=["fdc_id", "nutrient_id", "amount"], low_memory=False)
            fn = fn[fn["fdc_id"].isin(f_ids) & fn["nutrient_id"].isin(nid_map.keys())]
            piv = fn.pivot_table(index="fdc_id", columns="nutrient_id", values="amount", aggfunc="first")
            piv = piv.rename(columns=nid_map)
            for col in nid_map.values():
                if col not in piv.columns:
                    piv[col] = None
            merged = foods.merge(piv, left_on="fdc_id", right_index=True, how="left")
            ins = []
            for row in merged.itertuples(index=False):
                fid = int(row.fdc_id)
                if fid in seen_fdc:
                    continue
                seen_fdc.add(fid)
                ins.append((
                    fid, str(row.description).strip(), norm_key(row.description), str(row.data_type),
                    None if pd.isna(row.energy_kcal) else round(float(row.energy_kcal), 2),
                    None if pd.isna(row.protein_g) else round(float(row.protein_g), 2),
                    None if pd.isna(row.fat_g) else round(float(row.fat_g), 2),
                    None if pd.isna(row.carbs_g) else round(float(row.carbs_g), 2),
                    None if pd.isna(row.fiber_g) else round(float(row.fiber_g), 2),
                    None if pd.isna(row.iron_mg) else round(float(row.iron_mg), 2),
                    None if pd.isna(row.calcium_mg) else round(float(row.calcium_mg), 2),
                    None if pd.isna(row.sodium_mg) else round(float(row.sodium_mg), 2),
                    None if pd.isna(row.potassium_mg) else round(float(row.potassium_mg), 2),
                    None if pd.isna(row.vitamin_b12_ug) else round(float(row.vitamin_b12_ug), 2),
                    None if pd.isna(row.folate_ug) else round(float(row.folate_ug), 2),
                    None if pd.isna(row.vitamin_c_mg) else round(float(row.vitamin_c_mg), 2),
                    None if pd.isna(row.vitamin_d_ug) else round(float(row.vitamin_d_ug), 2),
                ))
            conn.executemany(
                """INSERT OR REPLACE INTO nutrition_foods_usda
                   (fdc_id, description, description_norm, data_type, energy_kcal, protein_g, fat_g, carbs_g, fiber_g,
                    iron_mg, calcium_mg, sodium_mg, potassium_mg, vitamin_b12_ug, folate_ug, vitamin_c_mg, vitamin_d_ug)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ins,
            )
            conn.commit()
            total_foods += len(ins)
        except Exception as exc:
            print(f"  USDA err ({food_csv.name}): {exc}", flush=True)
    if total_foods:
        docs.append({
            "source_id": "mk-usda-fdc",
            "title": "USDA FoodData Central Reference Nutrition Database",
            "author_org": "U.S. Department of Agriculture (CC0 1.0)",
            "source_url": "https://fdc.nal.usda.gov/",
            "medical_topic": "nutrition",
            "jurisdiction": "International reference (U.S. whole foods per 100g)",
            "evidence_type": "structured_nutrition_database",
            "text": (
                f"USDA FoodData Central (SR Legacy 2018-04 + Foundation Foods 2025-04-24): {total_foods:,} generic foods indexed numerically per 100g "
                "in Inochi SQLite (calories, protein, fat, carbs, fiber, iron, calcium, sodium, potassium, vitamin B12, folate, vitamin C, vitamin D)."
            ),
        })
    print(f"  USDA FDC: {total_foods:,} generic foods indexed", flush=True)


def process_icd11(conn: sqlite3.Connection, docs: List[Dict[str, Any]]) -> None:
    i_dir = EXT_ROOT / "terminology" / "icd11_mms"
    if not i_dir.exists():
        return
    txt_files = sorted(i_dir.rglob("SimpleTabulation*.txt"))
    if not txt_files:
        return
    try:
        df = pd.read_csv(txt_files[0], sep="\t", low_memory=False)
        ins = []
        for row in df.itertuples(index=False):
            code = str(getattr(row, "Code", "") or "").strip()
            if code.lower() == "nan":
                code = ""
            title = str(getattr(row, "Title", "") or "").strip().lstrip("- ").strip()
            if not title or title.lower() == "nan":
                continue
            chap = str(getattr(row, "ChapterNo", "") or "").strip()
            ckind = str(getattr(row, "ClassKind", "") or "").strip()
            depth = getattr(row, "DepthInKind", None)
            ins.append((code, title, norm_key(title), chap, ckind, int(depth) if pd.notna(depth) else None))
        conn.executemany(
            "INSERT INTO icd11_codes (code, title, title_norm, chapter_no, class_kind, depth_in_kind) VALUES (?,?,?,?,?,?)",
            ins,
        )
        conn.commit()
        docs.append({
            "source_id": "mk-icd11-2026-01",
            "title": "WHO ICD-11 MMS Classification (2026-01 Release)",
            "author_org": "World Health Organization (CC BY-ND 3.0 IGO)",
            "source_url": "https://icd.who.int/browse11",
            "medical_topic": "terminology",
            "jurisdiction": "International",
            "evidence_type": "medical_terminology",
            "text": (
                f"WHO ICD-11 Mortality and Morbidity Statistics (2026-01 release) loaded into Inochi SQLite ({len(ins):,} entities with official codes, titles, chapters, and hierarchy). "
                "Supports standardized disease terminology lookup (e.g., anaemia, diabetes, CKD, liver disease, thyroid disorders, cardiovascular disease)."
            ),
        })
        print(f"  ICD-11: {len(ins):,} classification entries indexed", flush=True)
    except Exception as exc:
        print(f"  ICD-11 err: {exc}", flush=True)


_BOILERPLATE_CHUNK_RE = re.compile(
    r"(isbn\s*978|all rights reserved|reproduced in any form|printed in india|"
    r"creative commons|this translation was not created|disclaimer along with|"
    r"acknowledg(?:e)?ments|suggested citation|cataloguing-in-publication|"
    r"table of contents|list of tables|list of figures|list of contributors|"
    r"visit our web portal|direct or indirect consequences|kindly visit|"
    r"without prior permission|©\s*(?:world health|indian council|icmr)|"
    r"name and affiliated institute|expert groups|"
    r"shall be the binding and authentic edition|delimitation of its frontiers|"
    r"dotted lines on maps represent|warranty of any kind)",
    re.IGNORECASE,
)

_CLEAN_PDF_TITLES = {
    "1725952292_ent_acute_rhinosinusitis": "ICMR STW Acute Rhinosinusitis",
    "1768823342_cardiology_1-4": "ICMR STW Cardiology — Chest Pain & ACS",
    "1768823342_cardiology_1-5": "ICMR STW Cardiology — Heart Failure",
    "1768823342_cardiology_1-6": "ICMR STW Cardiology — Ischemic Heart Disease",
    "1768823343_cardiology_1-1": "ICMR STW Cardiology — Arrhythmia & AF",
    "1768823345_cardiology_1-3": "ICMR STW Cardiology — Syncope & Evaluation",
    "1771492063_bradyarrthymia13_2_2": "ICMR STW Cardiology — Bradyarrhythmia",
    "1778941063_hypertensioninadults_final": "ICMR STW Adult Hypertension",
    "1793170680_1725444938_stw_manual_v1_stw_i": "ICMR STW Manual v1",
    "1793170714_cardiologyall": "ICMR STW Cardiology Compendium",
    "IFCT2017": "IFCT 2017 Indian Food Composition Tables",
    "WHO_Classification_Diabetes_Mellitus_2019": "WHO Classification of Diabetes Mellitus 2019",
    "WHO_Global_Report_Hypertension_2023": "WHO Global Report on Hypertension 2023",
    "WHO_Haemoglobin_Cutoffs_Anaemia_2024": "WHO Haemoglobin Cutoffs for Anaemia 2024",
    "WHO_HEARTS_CVD_Technical_Package": "WHO HEARTS CVD Technical Package",
    "WHO_Iodine_Deficiency_Disorders": "WHO Iodine Deficiency Disorders Guide",
}


def _strip_pdf_footer_noise(text: str) -> str:
    cleaned = re.sub(
        r"Disclaimer:.*?stw\.icmr\.org\.in\)?\s*for more information\.?",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"©\s*Indian Council of Medical Research.*?(?:\.|$)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _is_low_signal_or_boilerplate(seg: str) -> bool:
    if len(seg) < 180:
        return True
    if _BOILERPLATE_CHUNK_RE.search(seg):
        return True
    if seg.count(".") / max(1, len(seg)) > 0.08:
        return True
    # Reject table-of-contents / index lines with high standalone page-number density
    page_num_hits = len(re.findall(r"[A-Za-z]\s+\d{1,3}(?:\s|$)", seg))
    if page_num_hits >= 9:
        return True
    # Reject bibliography / citation blocks
    year_hits = len(re.findall(r"\b(?:19|20)\d{2}[;),.]", seg))
    if year_hits >= 6 and seg.count(";") >= 4:
        return True
    # Reject pages where >28% of words are ALL-CAPS directory headers
    words = re.findall(r"[A-Za-z]{3,}", seg)
    if words and (sum(1 for w in words if w.isupper()) / len(words)) > 0.45:
        return True
    # Reject TOC lines listing multiple "Table N: ... <page>" entries
    if len(re.findall(r"\bTable\s+\d+\s*:", seg, flags=re.IGNORECASE)) >= 3:
        return True
    # Must contain actual prose punctuation/sentences
    letters = sum(1 for ch in seg if ch.isalpha())
    if letters / max(1, len(seg)) < 0.55:
        return True
    return False


def chunk_guideline_text(raw_text: str, max_chars: int = 1100, max_chunks: int = 10) -> List[str]:
    if not raw_text or len(raw_text) < 180:
        return []
    pages = re.split(r"---\s*PAGE\s+\d+\s*---", raw_text)
    pages = [p.strip() for p in pages if p and p.strip()]
    # On large multi-page WHO/IFCT/STW books, skip front matter cover/copyright/TOC pages first
    if len(pages) >= 20:
        candidate_pages = pages[min(10, len(pages) // 6) :]
    elif len(pages) >= 8:
        candidate_pages = pages[2:]
    else:
        candidate_pages = pages

    # Sample evenly across the remaining clinical pages instead of clustering only on front pages
    if len(candidate_pages) > max_chunks * 2:
        step = max(1, len(candidate_pages) // (max_chunks * 2))
        sampled = candidate_pages[::step]
    else:
        sampled = candidate_pages

    chunks: List[str] = []
    seen_prefix = set()
    for pg in sampled:
        if len(chunks) >= max_chunks:
            break
        cleaned = _strip_pdf_footer_noise(pg)
        if not cleaned:
            continue
        # Slide through the page in max_chars windows to find clean prose
        for pos in range(0, min(len(cleaned), max_chars * 3), max_chars):
            seg = cleaned[pos : pos + max_chars].strip()
            if _is_low_signal_or_boilerplate(seg):
                continue
            sig = seg[:100].lower()
            if sig in seen_prefix:
                continue
            seen_prefix.add(sig)
            chunks.append(seg)
            break
    return chunks


def process_guidelines_and_ifct(docs: List[Dict[str, Any]]) -> None:
    pdf_sources = [
        ("who_guidelines", "guidelines", "World Health Organization", "https://iris.who.int/", "who_guideline"),
        ("icmr_guidelines", "guidelines", "ICMR / DHR India", "https://stw.icmr.org.in/", "icmr_guideline"),
        ("ifct_2017", "nutrition", "ICMR-NIN (IFCT 2017)", "https://www.nin.res.in/ebooks/IFCT2017.pdf", "indian_nutrition_table"),
        ("nlem_india", "medicines", "MoHFW / NPPA India (NLEM 2022)", "https://nppa.gov.in/", "essential_medicines_list"),
    ]
    for ds_id, cat, org, url, ev_type in pdf_sources:
        d = EXT_ROOT / cat / ds_id
        if not d.exists():
            continue
        for txt_file in sorted(d.glob("*.extracted.txt")):
            raw = txt_file.read_text(encoding="utf-8", errors="ignore")
            stem_key = txt_file.stem.replace(".extracted", "")
            title_base = _CLEAN_PDF_TITLES.get(stem_key, stem_key.replace("_", " "))
            chunks = chunk_guideline_text(raw, max_chars=1100, max_chunks=10)
            for idx, ch in enumerate(chunks):
                docs.append({
                    "source_id": f"mk-{ds_id}-{txt_file.stem[:20]}-p{idx}",
                    "title": f"{title_base} (Excerpt {idx + 1})",
                    "author_org": org,
                    "source_url": url,
                    "medical_topic": cat,
                    "jurisdiction": "India" if "ICMR" in org or "MoHFW" in org else "International",
                    "evidence_type": ev_type,
                    "text": ch,
                })
            print(f"  PDF text [{title_base}]: {len(chunks)} curated excerpts", flush=True)


def index_into_qdrant(docs: List[Dict[str, Any]]) -> int:
    backend_dir = REPO_ROOT / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    from app.db.sqlite_db import now_iso as db_now, sqlite_db
    from app.services.rag import medical_knowledge_rag

    with sqlite_db.connect() as conn:
        stale_ids = [
            str(r["source_id"])
            for r in conn.execute("SELECT source_id FROM medical_knowledge_sources WHERE source_id LIKE 'mk-%'").fetchall()
        ]
        new_ids = {d["source_id"] for d in docs}
        for sid in stale_ids:
            if sid not in new_ids:
                try:
                    medical_knowledge_rag.delete_document(sid)
                except Exception:
                    pass
                conn.execute("DELETE FROM medical_knowledge_sources WHERE source_id = ?", (sid,))
        # Also remove stale Qdrant points whose source_id starts with mk- and is no longer generated
        try:
            client = medical_knowledge_rag._get_client()
            if client.collection_exists("aditya_medical_knowledge"):
                offset = None
                q_stale: set[str] = set()
                while True:
                    pts, offset = client.scroll("aditya_medical_knowledge", limit=200, offset=offset, with_payload=True, with_vectors=False)
                    for p in pts:
                        psid = str((p.payload or {}).get("source_id") or "")
                        if psid.startswith("mk-") and psid not in new_ids:
                            q_stale.add(psid)
                    if offset is None:
                        break
                for sid in q_stale:
                    medical_knowledge_rag.delete_document(sid)
                if q_stale:
                    print(f"  Pruned {len(q_stale)} stale mk-* sources from Qdrant", flush=True)
        except Exception as exc:
            print(f"  Stale prune skipped: {exc}", flush=True)

    indexed_docs = 0
    for doc in docs:
        sid = doc["source_id"]
        meta = {
            "author_org": doc.get("author_org", ""),
            "source_url": doc.get("source_url", ""),
            "medical_topic": doc.get("medical_topic", "general"),
            "jurisdiction": doc.get("jurisdiction", "International"),
            "evidence_type": doc.get("evidence_type", "clinical_guideline"),
            "approval_status": "approved",
        }
        try:
            cnt = medical_knowledge_rag.index_document(
                source_id=sid,
                title=doc["title"],
                text=doc["text"],
                metadata=meta,
            )
            ts = db_now()
            with sqlite_db.connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO medical_knowledge_sources
                    (source_id, title, author_org, source_url, publication_date, last_reviewed_date,
                     version, medical_topic, jurisdiction, evidence_type, approval_status, expiry_date,
                     chunk_count, approved_by_user_id, created_at, updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        sid, doc["title"], meta["author_org"], meta["source_url"],
                        "", ts[:10], "1.0", meta["medical_topic"], meta["jurisdiction"],
                        meta["evidence_type"], "approved", "", cnt, "system-import", ts, ts,
                    ),
                )
            indexed_docs += 1
        except Exception as exc:
            print(f"  QDRANT index skip {sid}: {exc}", flush=True)
    print(f"  QDRANT indexed {indexed_docs}/{len(docs)} curated documents into aditya_medical_knowledge", flush=True)
    return indexed_docs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-qdrant", action="store_true", help="Also upsert curated docs into aditya_medical_knowledge Qdrant collection")
    args = parser.parse_args()

    PROC_ROOT.mkdir(parents=True, exist_ok=True)
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    status_map: Dict[str, Any] = json.loads(STATUS_PATH.read_text(encoding="utf-8")) if STATUS_PATH.exists() else {}

    conn = sqlite3.connect(str(REF_DB_PATH))
    init_db(conn)
    for ds in registry["datasets"]:
        conn.execute(
            "INSERT OR REPLACE INTO dataset_provenance (id, name, categories, version, license, population, limitations, processed_at) VALUES (?,?,?,?,?,?,?,?)",
            (ds["id"], ds["name"], ",".join(ds["categories"]), ds["version"], ds["license"], ds["population"], ds["limitations"], now_iso()),
        )
    conn.commit()

    docs: List[Dict[str, Any]] = []
    print("\n=== PROCESSING STRUCTURED DB & CURATED RAG DOCUMENTS ===", flush=True)
    process_nhanes(conn, docs)
    process_uci_tabular(conn, docs)
    process_ptb_xl(conn, docs)
    process_sider(conn, docs)
    process_faers(conn, docs)
    process_usda(conn, docs)
    process_icd11(conn, docs)
    process_guidelines_and_ifct(docs)
    conn.close()

    with QDRANT_JSONL_PATH.open("w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    print(f"\nSaved structured DB: {REF_DB_PATH} ({REF_DB_PATH.stat().st_size/1048576:.2f} MB)", flush=True)
    print(f"Saved curated docs JSONL: {QDRANT_JSONL_PATH} ({len(docs)} documents)", flush=True)

    indexed = 0
    if args.index_qdrant:
        indexed = index_into_qdrant(docs)

    for ds in registry["datasets"]:
        ds_id = ds["id"]
        prev = status_map.get(ds_id, {})
        has_ext = bool(prev.get("extracted"))
        status_map[ds_id] = {
            **prev,
            "processed": has_ext,
            "integrated": bool(has_ext and (args.index_qdrant and indexed > 0)),
            "updated_at": now_iso(),
        }
    STATUS_PATH.write_text(json.dumps(status_map, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
