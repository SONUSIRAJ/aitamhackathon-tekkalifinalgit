"""
Safe archive extractor and PDF text extractor for Inochi medical_knowledge/.

- Extracts .zip and .gz archives from raw/<category>/<dataset_id>/ into extracted/<category>/<dataset_id>/
- Enforces Zip Slip path-traversal protection
- Leaves raw/ files untouched
- Copies uncompressed original data files (.xpt, .csv, .tsv, .txt, .md, .pdf) into extracted/
- Extracts searchable UTF-8 text (.extracted.txt) alongside PDF files using pypdf
- Records exact extracted byte sizes and per-dataset extraction status in metadata/dataset_status.json
"""

from __future__ import annotations

import gzip
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from pypdf import PdfReader

MK_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = MK_ROOT / "raw"
EXT_ROOT = MK_ROOT / "extracted"
STATUS_PATH = MK_ROOT / "metadata" / "dataset_status.json"
MANIFEST_PATH = MK_ROOT / "metadata" / "download_manifest.json"
MAX_PDF_PAGES_TEXT = 120


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_extract_zip(zpath: Path, dest_dir: Path) -> List[str]:
    extracted_names: List[str] = []
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zpath, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            target = (dest_dir / info.filename).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise ValueError(f"Unsafe zip member path rejected: {info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.stat().st_size != info.file_size:
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            extracted_names.append(str(target.relative_to(EXT_ROOT)).replace("\\", "/"))
    return extracted_names


def _extract_gzip(gz_path: Path, dest_dir: Path) -> str:
    out_name = gz_path.name[:-3] if gz_path.name.lower().endswith(".gz") else (gz_path.name + ".out")
    out_path = dest_dir / out_name
    if not out_path.exists() or out_path.stat().st_size == 0:
        with gzip.open(gz_path, "rb") as src, out_path.open("wb") as dst:
            shutil.copyfileobj(src, dst)
    return str(out_path.relative_to(EXT_ROOT)).replace("\\", "/")


def _extract_pdf_text(pdf_path: Path, out_txt: Path) -> Dict[str, Any]:
    if out_txt.exists() and out_txt.stat().st_size > 0:
        return {"txt_bytes": out_txt.stat().st_size, "cached": True}
    reader = PdfReader(str(pdf_path))
    total_pages = len(reader.pages)
    pages_to_read = min(total_pages, MAX_PDF_PAGES_TEXT)
    chunks: List[str] = []
    for i in range(pages_to_read):
        try:
            text = (reader.pages[i].extract_text() or "").strip()
        except Exception:
            text = ""
        if text:
            chunks.append(f"\n--- PAGE {i + 1} ---\n{text}")
    out_txt.write_text("\n".join(chunks), encoding="utf-8")
    return {
        "total_pages": total_pages,
        "extracted_pages": pages_to_read,
        "txt_bytes": out_txt.stat().st_size,
    }


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    status_map: Dict[str, Any] = json.loads(STATUS_PATH.read_text(encoding="utf-8")) if STATUS_PATH.exists() else {}

    for ds_id, ds_info in manifest.get("datasets", {}).items():
        cat = ds_info["primary_category"]
        raw_dir = RAW_ROOT / cat / ds_id
        ext_dir = EXT_ROOT / cat / ds_id
        errors: List[str] = []
        outputs: List[str] = []

        if not raw_dir.exists() or not any(raw_dir.iterdir()):
            continue

        ext_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n=== EXTRACT [{ds_id}] ===", flush=True)
        for src in sorted(raw_dir.iterdir()):
            if not src.is_file() or src.name.endswith(".part"):
                continue
            low = src.name.lower()
            try:
                if low.endswith(".zip"):
                    names = _safe_extract_zip(src, ext_dir)
                    outputs.extend(names)
                    print(f"  ZIP {src.name} -> {len(names)} files", flush=True)
                elif low.endswith(".gz"):
                    out_rel = _extract_gzip(src, ext_dir)
                    outputs.append(out_rel)
                    print(f"  GZ  {src.name} -> {Path(out_rel).name}", flush=True)
                else:
                    dest = ext_dir / src.name
                    if not dest.exists() or dest.stat().st_size != src.stat().st_size:
                        shutil.copy2(src, dest)
                    outputs.append(str(dest.relative_to(EXT_ROOT)).replace("\\", "/"))
                    if low.endswith(".pdf"):
                        txt_path = ext_dir / f"{src.stem}.extracted.txt"
                        info = _extract_pdf_text(src, txt_path)
                        outputs.append(str(txt_path.relative_to(EXT_ROOT)).replace("\\", "/"))
                        print(f"  PDF {src.name} -> {txt_path.name} ({info.get('txt_bytes', 0)} B)", flush=True)
                    else:
                        print(f"  CP  {src.name} ({src.stat().st_size/1024:.1f} KB)", flush=True)
            except Exception as exc:
                msg = f"{src.name}: {exc}"
                errors.append(msg)
                print(f"  ERR {msg}", flush=True)

        ext_bytes = _dir_size(ext_dir)
        prev = status_map.get(ds_id, {})
        status_map[ds_id] = {
            **prev,
            "extracted": len(outputs) > 0,
            "extracted_files_count": len(outputs),
            "extracted_bytes": ext_bytes,
            "extraction_errors": errors,
            "updated_at": now_iso(),
        }

    STATUS_PATH.write_text(json.dumps(status_map, indent=2), encoding="utf-8")
    total_ext = _dir_size(EXT_ROOT)
    print(f"\n=== EXTRACT SUMMARY === total_extracted={total_ext/1048576:.2f} MB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
