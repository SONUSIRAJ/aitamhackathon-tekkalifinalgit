"""Generate DOWNLOAD_REPORT.md, DATASET_INVENTORY.md, and MISSING_DATASETS.md from real metadata."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MK_ROOT = Path(__file__).resolve().parents[1]
META = MK_ROOT / "metadata"
REPORTS = MK_ROOT / "reports"
REF_DB = MK_ROOT / "processed" / "medical_reference.db"
QDRANT_JSONL = MK_ROOT / "processed" / "qdrant_knowledge_docs.jsonl"


def mb(b: int) -> str:
    return f"{(b or 0) / (1024 * 1024):.2f} MB"


def main() -> int:
    REPORTS.mkdir(parents=True, exist_ok=True)
    reg = json.loads((META / "dataset_registry.json").read_text(encoding="utf-8"))
    manifest = json.loads((META / "download_manifest.json").read_text(encoding="utf-8"))
    status = json.loads((META / "dataset_status.json").read_text(encoding="utf-8"))
    val = json.loads((META / "validation_report.json").read_text(encoding="utf-8")) if (META / "validation_report.json").exists() else {"datasets": {}}

    ds_list = reg["datasets"]
    downloaded_cnt = sum(1 for d in ds_list if status.get(d["id"], {}).get("downloaded"))
    awaiting_cnt = sum(1 for d in ds_list if "awaiting_authorization" in str(status.get(d["id"], {}).get("download_status", "")))
    unavailable_cnt = sum(1 for d in ds_list if status.get(d["id"], {}).get("download_status") in ("unavailable_portal_only", "error_or_unavailable"))
    total_raw = sum(status.get(d["id"], {}).get("raw_bytes", 0) for d in ds_list)
    total_ext = sum(status.get(d["id"], {}).get("extracted_bytes", 0) for d in ds_list)

    # DB counts
    db_counts = {}
    if REF_DB.exists():
        conn = sqlite3.connect(str(REF_DB))
        for tbl in ("dataset_provenance", "lab_reference_stats", "drug_safety_sider", "drug_indications_sider", "faers_top_signals", "nutrition_foods_usda", "icd11_codes", "ecg_scp_codes"):
            try:
                db_counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            except Exception:
                db_counts[tbl] = 0
        conn.close()
    q_docs = sum(1 for _ in QDRANT_JSONL.open(encoding="utf-8")) if QDRANT_JSONL.exists() else 0

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # 1. DOWNLOAD_REPORT.md
    rows = [
        "| Dataset | Categories | Downloaded | Extracted | Validated | Integrated | Raw Size | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    errors_lines = []
    for d in ds_list:
        s = status.get(d["id"], {})
        m = manifest.get("datasets", {}).get(d["id"], {})
        rows.append(
            f"| {d['name']} | {', '.join(d['categories'])} | "
            f"{'Yes' if s.get('downloaded') else 'No'} | "
            f"{'Yes' if s.get('extracted') else 'No'} | "
            f"{'Yes' if s.get('validated') else 'No'} | "
            f"{'Yes' if s.get('integrated') else 'No'} | "
            f"{mb(s.get('raw_bytes', 0))} | `{s.get('download_status', 'pending')}` |"
        )
        for f in m.get("files", []):
            if f.get("status") not in ("downloaded", "cached"):
                errors_lines.append(f"- `{d['id']}/{f['name']}`: `{f.get('status')}` — {f.get('error', '')}")
        for e in s.get("extraction_errors", []):
            errors_lines.append(f"- extract `{d['id']}`: {e}")

    dl_md = "\n".join([
        "# Inochi — Medical Dataset Download Report",
        f"_Generated: {ts}_",
        "",
        "## Summary",
        f"- **Total unique resources in registry:** {len(ds_list)} (deduplicated across 12 categories)",
        f"- **Downloaded (including open demos / partial metadata):** {downloaded_cnt}",
        f"- **Awaiting authorization (full restricted or agreement-gated):** {awaiting_cnt}",
        f"- **Portal-only / unavailable via automated HTTP:** {unavailable_cnt}",
        f"- **Total raw download size:** {mb(total_raw)}",
        f"- **Total extracted size:** {mb(total_ext)}",
        f"- **Free disk on `C:`:** before `{manifest.get('free_gb_before')} GB` → after `{manifest.get('free_gb_after')} GB`",
        f"- **Storage root:** `{MK_ROOT}`",
        "",
        "## Clarification: CLCI",
        f"- **CLCI** = {reg.get('clarifications', {}).get('CLCI', '')}",
        "",
        "## Resource Status Table",
        *rows,
        "",
        "## Processed Knowledge Stores",
        f"- **Structured SQLite Reference DB:** `medical_knowledge/processed/medical_reference.db` ({mb(REF_DB.stat().st_size if REF_DB.exists() else 0)})",
        *(f"  - `{k}`: {v:,} rows" for k, v in db_counts.items()),
        f"- **Curated Qdrant Semantic Documents:** `medical_knowledge/processed/qdrant_knowledge_docs.jsonl` ({q_docs} documents indexed into `aditya_medical_knowledge`)",
        "",
        "## File-Level Warnings / Errors",
        *(errors_lines or ["- None."]),
        "",
    ])
    (REPORTS / "DOWNLOAD_REPORT.md").write_text(dl_md, encoding="utf-8")

    # 2. DATASET_INVENTORY.md
    inv = [
        "# Inochi — Validated Dataset Inventory",
        f"_Generated: {ts}_",
        "",
    ]
    for d in ds_list:
        vd = val.get("datasets", {}).get(d["id"])
        s = status.get(d["id"], {})
        inv.append(f"## {d['name']} (`{d['id']}`)")
        inv.append(f"- **Categories:** {', '.join(d['categories'])}")
        inv.append(f"- **Version:** {d['version']} | **License:** {d['license']}")
        inv.append(f"- **Official Source:** {d['official_page']}")
        inv.append(f"- **Population:** {d['population']}")
        inv.append(f"- **Limitations / Biases:** {d['limitations']}")
        inv.append(f"- **Storage:** `raw/{d['primary_category']}/{d['id']}/` ({mb(s.get('raw_bytes', 0))}) · `extracted/{d['primary_category']}/{d['id']}/` ({mb(s.get('extracted_bytes', 0))})")
        if vd:
            inv.append(f"- **Validation:** {vd['readable_files']}/{vd['checked_files']} checked files readable (total {vd['total_files']} files)")
            for f in vd["files"][:12]:
                extra = ""
                if "rows" in f:
                    extra = f" — {f['rows']:,} rows × {f['cols']} cols" + (" (sampled)" if f.get("sampled") else "")
                elif "chars" in f:
                    extra = f" — {f['chars']:,} chars"
                inv.append(f"  - `{f['file']}` ({mb(f['size_bytes'])}){extra} {'OK' if f.get('readable') else 'ERR'}")
        inv.append("")
    (REPORTS / "DATASET_INVENTORY.md").write_text("\n".join(inv), encoding="utf-8")

    # 3. MISSING_DATASETS.md
    miss = [
        "# Inochi — Restricted, Partial, & Manual-Access Datasets",
        f"_Generated: {ts}_",
        "",
        "No access controls, logins, or license agreements were bypassed. Follow the official steps below to add any remaining resources:",
        "",
    ]
    for d in ds_list:
        s = status.get(d["id"], {})
        st = s.get("download_status", "")
        if st == "downloaded":
            continue
        miss.append(f"## {d['name']} (`{d['id']}`) — `{st}`")
        miss.append(f"- **Official Page:** {d['official_page']}")
        miss.append(f"- **License / Gate:** {d['license']}")
        if d.get("access_instructions"):
            miss.append(f"- **Access Instructions:** {d['access_instructions']}")
        miss.append("")
    (REPORTS / "MISSING_DATASETS.md").write_text("\n".join(miss), encoding="utf-8")
    print(f"Reports written to {REPORTS}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
