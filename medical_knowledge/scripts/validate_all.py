"""
Readability, schema, missing-value, duplicate, and integrity validator for medical_knowledge/extracted/.

Generates metadata/validation_report.json and updates metadata/dataset_status.json.
"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

MK_ROOT = Path(__file__).resolve().parents[1]
EXT_ROOT = MK_ROOT / "extracted"
STATUS_PATH = MK_ROOT / "metadata" / "dataset_status.json"
REGISTRY_PATH = MK_ROOT / "metadata" / "dataset_registry.json"
VAL_REPORT_PATH = MK_ROOT / "metadata" / "validation_report.json"

MAX_INSPECT_BYTES = 120 * 1024 * 1024  # Avoid OOM on huge raw tables; sample head if larger


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def inspect_dataframe(df: pd.DataFrame, *, sampled: bool = False) -> Dict[str, Any]:
    rows, cols = df.shape
    missing_pct = {
        str(c): round(float(df[c].isna().mean() * 100.0), 1)
        for c in list(df.columns)[:40]
    }
    try:
        dup_count = int(df.duplicated().sum()) if rows <= 150000 else None
    except Exception:
        dup_count = None
    return {
        "rows": int(rows),
        "cols": int(cols),
        "sampled": sampled,
        "columns": [str(c) for c in list(df.columns)[:40]],
        "dtypes": {str(c): str(t) for c, t in list(df.dtypes.items())[:25]},
        "missing_pct_sample": {k: v for k, v in missing_pct.items() if v > 0} or {},
        "duplicates": dup_count,
    }


def validate_file(path: Path) -> Dict[str, Any]:
    low = path.name.lower()
    size = path.stat().st_size
    entry: Dict[str, Any] = {
        "file": str(path.relative_to(EXT_ROOT)).replace("\\", "/"),
        "size_bytes": size,
        "readable": False,
    }
    if size == 0:
        entry["error"] = "Zero-byte file"
        return entry

    try:
        if low.endswith(".xpt"):
            df = pd.read_sas(path, format="xport")
            entry.update(inspect_dataframe(df))
            entry["readable"] = True
        elif low.endswith(".csv"):
            if size > MAX_INSPECT_BYTES:
                df = pd.read_csv(path, nrows=50000, low_memory=False)
                entry.update(inspect_dataframe(df, sampled=True))
            else:
                df = pd.read_csv(path, low_memory=False, on_bad_lines="skip")
                entry.update(inspect_dataframe(df))
            entry["readable"] = True
        elif low.endswith(".tsv"):
            sep = "\t"
            if size > MAX_INSPECT_BYTES:
                df = pd.read_csv(path, sep=sep, nrows=50000, low_memory=False, header=None if "drug_names" in low or "drug_atc" in low or "meddra" in low else "infer")
                entry.update(inspect_dataframe(df, sampled=True))
            else:
                no_hdr = any(k in low for k in ("drug_names", "drug_atc", "meddra_all_se", "meddra_all_indications", "meddra_freq"))
                df = pd.read_csv(path, sep=sep, low_memory=False, on_bad_lines="skip", header=None if no_hdr else "infer")
                entry.update(inspect_dataframe(df))
            entry["readable"] = True
        elif low.endswith(".txt") and "$" in path.read_text(encoding="utf-8", errors="ignore")[:2000]:
            # FDA FAERS $-delimited ASCII file
            df = pd.read_csv(path, sep="$", nrows=20000, low_memory=False, encoding="latin-1", on_bad_lines="skip")
            entry.update(inspect_dataframe(df, sampled=(size > 5 * 1024 * 1024)))
            entry["readable"] = True
        elif low.endswith(".txt") or low.endswith(".md"):
            txt = path.read_text(encoding="utf-8", errors="ignore")
            entry["readable"] = len(txt.strip()) > 0
            entry["chars"] = len(txt)
            entry["lines"] = len(txt.splitlines())
        elif low.endswith(".pdf"):
            with path.open("rb") as f:
                magic = f.read(5)
            entry["readable"] = magic == b"%PDF-"
            entry["magic"] = magic.decode("ascii", errors="ignore")
        elif low.endswith(".xlsx"):
            wb = pd.read_excel(path, nrows=1000)
            entry.update(inspect_dataframe(wb, sampled=True))
            entry["readable"] = True
        elif low.endswith(".zip"):
            with zipfile.ZipFile(path, "r") as zf:
                entry["readable"] = zf.testzip() is None
                entry["members"] = len(zf.namelist())
        else:
            # Other research files (e.g., UCI .data/.names/.arff)
            with path.open("rb") as f:
                sample = f.read(512)
            entry["readable"] = len(sample) > 0
            entry["preview_bytes"] = len(sample)
    except Exception as exc:
        entry["readable"] = False
        entry["error"] = str(exc)[:250]

    return entry


def main() -> int:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    status_map: Dict[str, Any] = json.loads(STATUS_PATH.read_text(encoding="utf-8")) if STATUS_PATH.exists() else {}
    report: Dict[str, Any] = {"generated_at": now_iso(), "datasets": {}}

    for ds in registry["datasets"]:
        ds_id = ds["id"]
        cat = ds["primary_category"]
        ext_dir = EXT_ROOT / cat / ds_id
        if not ext_dir.exists():
            continue

        all_files = sorted(p for p in ext_dir.rglob("*") if p.is_file())
        if not all_files:
            continue

        print(f"\n=== VALIDATE [{ds_id}] ({len(all_files)} files) ===", flush=True)
        # Validate up to 40 key files per dataset so multi-file UCI archives stay snappy
        checked = [validate_file(p) for p in all_files[:40]]
        readable_ok = sum(1 for c in checked if c.get("readable"))
        errors = [f"{c['file']}: {c['error']}" for c in checked if c.get("error")]

        report["datasets"][ds_id] = {
            "name": ds["name"],
            "version": ds["version"],
            "population": ds["population"],
            "limitations": ds["limitations"],
            "total_files": len(all_files),
            "checked_files": len(checked),
            "readable_files": readable_ok,
            "errors": errors,
            "files": checked,
        }
        prev = status_map.get(ds_id, {})
        status_map[ds_id] = {
            **prev,
            "validated": (readable_ok > 0 and len(errors) == 0) or (readable_ok >= max(1, len(checked) - 1)),
            "validation_readable_files": readable_ok,
            "validation_checked_files": len(checked),
            "validation_errors": errors[:10],
            "updated_at": now_iso(),
        }
        print(f"  readable={readable_ok}/{len(checked)} errors={len(errors)}", flush=True)

    VAL_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    STATUS_PATH.write_text(json.dumps(status_map, indent=2), encoding="utf-8")
    print("\n=== VALIDATE COMPLETE ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
