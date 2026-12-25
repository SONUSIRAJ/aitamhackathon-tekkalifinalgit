"""
Resumable, checksum-verified, disk-space-safe downloader for Inochi medical_knowledge/.

- Reads official definitions from metadata/dataset_registry.json
- Supports HTTP Range resume via .part files and bounded exponential-backoff retries
- Verifies SHA-256 against official PhysioNet SHA256SUMS.txt where available
- Never bypasses login/credentialing/anti-bot gates; marks restricted items awaiting_authorization
- Deduplicates shared datasets (e.g., NHANES stored once under primary_category='anaemia')
- Idempotent: safe to rerun after interruption without re-downloading verified files
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

MK_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = MK_ROOT / "metadata" / "dataset_registry.json"
MANIFEST_PATH = MK_ROOT / "metadata" / "download_manifest.json"
STATUS_PATH = MK_ROOT / "metadata" / "dataset_status.json"
RAW_ROOT = MK_ROOT / "raw"

MIN_FREE_GB = 5.0
HEADERS = {"User-Agent": "SUB-ROSA-Medical-Research/1.0 (+local-academic-rag)"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def free_gb(path: Path) -> float:
    usage = shutil.disk_usage(path)
    return usage.free / (1024 ** 3)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256sums(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            fname = Path(parts[-1]).name
            out[fname] = parts[0].lower()
    return out


def download_file_resumable(
    client: httpx.Client,
    url: str,
    dest: Path,
    *,
    max_retries: int = 3,
    max_mb: Optional[int] = None,
) -> Dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")

    if dest.exists() and dest.stat().st_size > 0:
        digest = sha256_file(dest)
        return {
            "name": dest.name,
            "url": url,
            "path": str(dest.relative_to(MK_ROOT)).replace("\\", "/"),
            "size_bytes": dest.stat().st_size,
            "sha256": digest,
            "status": "cached",
        }

    avail = free_gb(dest.parent)
    if avail < MIN_FREE_GB:
        return {
            "name": dest.name,
            "url": url,
            "status": "skipped_low_disk",
            "error": f"Free disk {avail:.2f} GB < reserve {MIN_FREE_GB:.1f} GB",
        }

    last_err = ""
    for attempt in range(1, max_retries + 1):
        try:
            existing = part.stat().st_size if part.exists() else 0
            req_headers = dict(HEADERS)
            if existing > 0:
                req_headers["Range"] = f"bytes={existing}-"

            with client.stream("GET", url, headers=req_headers) as resp:
                if resp.status_code == 416 and existing > 0:
                    part.replace(dest)
                    return {
                        "name": dest.name,
                        "url": url,
                        "path": str(dest.relative_to(MK_ROOT)).replace("\\", "/"),
                        "size_bytes": dest.stat().st_size,
                        "sha256": sha256_file(dest),
                        "status": "downloaded",
                    }
                if resp.status_code in (401, 403):
                    return {
                        "name": dest.name,
                        "url": url,
                        "status": "restricted_http",
                        "http_status": resp.status_code,
                        "error": f"HTTP {resp.status_code} (access restricted or requires authentication)",
                    }
                if resp.status_code >= 400:
                    last_err = f"HTTP {resp.status_code}"
                    if resp.status_code == 404:
                        return {"name": dest.name, "url": url, "status": "not_found", "http_status": 404, "error": last_err}
                    raise RuntimeError(last_err)

                ct = (resp.headers.get("content-type") or "").lower()
                # Reject login/HTML pages masquerading as binary downloads
                if dest.suffix.lower() in {".xpt", ".zip", ".gz", ".pdf", ".csv", ".tsv"} and "text/html" in ct:
                    snippet = next(resp.iter_bytes(512), b"").decode("utf-8", errors="ignore").lower()
                    if any(k in snippet for k in ("captcha", "cloudflare", "verify you are human", "sign in", "login", "<html", "<!doctype")):
                        return {
                            "name": dest.name,
                            "url": url,
                            "status": "html_gate_or_redirect",
                            "http_status": resp.status_code,
                            "error": f"Received HTML page instead of {dest.suffix} ({ct})",
                        }

                mode = "ab" if (resp.status_code == 206 and existing > 0) else "wb"
                written = existing if mode == "ab" else 0
                cl_header = resp.headers.get("content-length")
                total_expected = int(cl_header) + written if (cl_header and cl_header.isdigit()) else None

                if max_mb and total_expected and total_expected > max_mb * 1024 * 1024:
                    return {
                        "name": dest.name,
                        "url": url,
                        "status": "skipped_too_large",
                        "size_bytes": total_expected,
                        "error": f"File size {total_expected/1048576:.1f} MB exceeds cap {max_mb} MB",
                    }

                print(f"  -> downloading {dest.name} (resume={written} B, expected={total_expected or '?'})", flush=True)
                last_report = time.monotonic()
                with part.open(mode) as out:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        if not chunk:
                            continue
                        written += len(chunk)
                        if max_mb and written > max_mb * 1024 * 1024:
                            out.close()
                            part.unlink(missing_ok=True)
                            return {
                                "name": dest.name,
                                "url": url,
                                "status": "skipped_too_large",
                                "size_bytes": written,
                                "error": f"Exceeded size cap {max_mb} MB while streaming",
                            }
                        if free_gb(dest.parent) < MIN_FREE_GB:
                            out.close()
                            return {
                                "name": dest.name,
                                "url": url,
                                "status": "paused_low_disk",
                                "size_bytes": written,
                                "error": "Paused to keep disk reserve >= 5 GB",
                            }
                        out.write(chunk)
                        if time.monotonic() - last_report >= 5.0:
                            pct = f"{written / total_expected * 100:.1f}%" if total_expected else f"{written/1048576:.1f} MB"
                            print(f"     {dest.name}: {pct}", flush=True)
                            last_report = time.monotonic()

            if written == 0:
                part.unlink(missing_ok=True)
                raise RuntimeError("Empty 0-byte download")
            part.replace(dest)
            digest = sha256_file(dest)
            print(f"  OK {dest.name} ({written/1048576:.2f} MB) sha256={digest[:12]}...", flush=True)
            return {
                "name": dest.name,
                "url": url,
                "path": str(dest.relative_to(MK_ROOT)).replace("\\", "/"),
                "size_bytes": written,
                "sha256": digest,
                "status": "downloaded",
            }
        except Exception as exc:
            last_err = str(exc)
            print(f"  RETRY {attempt}/{max_retries} {dest.name}: {last_err}", flush=True)
            if attempt < max_retries:
                time.sleep(1.5 * attempt)

    return {"name": dest.name, "url": url, "status": "error", "error": last_err}


def discover_who_iris_files(client: httpx.Client, handles: List[Dict[str, str]]) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    for h in handles:
        handle = h["handle"]
        fname = h["filename"]
        try:
            r = client.get("https://iris.who.int/server/api/pid/find", params={"id": handle})
            if r.status_code != 200:
                print(f"  WHO handle {handle}: HTTP {r.status_code}", flush=True)
                continue
            item_uuid = r.json().get("uuid")
            if not item_uuid:
                continue
            br = client.get(f"https://iris.who.int/server/api/core/items/{item_uuid}/bundles")
            if br.status_code != 200:
                continue
            for b in br.json().get("_embedded", {}).get("bundles", []):
                if b.get("name") == "ORIGINAL":
                    href = b["_links"]["bitstreams"]["href"]
                    bs = client.get(href).json()
                    for bit in bs.get("_embedded", {}).get("bitstreams", []):
                        bname = str(bit.get("name") or "")
                        if bname.lower().endswith(".pdf"):
                            found.append({
                                "name": fname,
                                "url": bit["_links"]["content"]["href"],
                                "official_filename": bname,
                                "handle": handle,
                                "expected_bytes": bit.get("sizeBytes"),
                            })
                            break
        except Exception as exc:
            print(f"  WHO handle {handle} err: {exc}", flush=True)
    return found


def discover_drugcentral_latest(client: httpx.Client) -> List[Dict[str, str]]:
    """Prefer DrugCentral 2023/ TSV exports if present on the official UNM mirror."""
    try:
        r = client.get("https://unmtid-shinyapps.net/download/DrugCentral/2023/")
        if r.status_code == 200:
            files = sorted(set(re.findall(r'href="([^"]+\.(?:tsv|tsv\.gz|csv|csv\.gz))"', r.text, re.I)))
            picked = [f for f in files if any(k in f.lower() for k in ("smile", "interaction", "target", "structure", "approval", "indication"))]
            if picked:
                return [{"name": f, "url": f"https://unmtid-shinyapps.net/download/DrugCentral/2023/{f}"} for f in picked[:6]]
    except Exception:
        pass
    return []


def discover_nlem_pdfs(client: httpx.Client) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    for page in [
        "https://nppa.gov.in/en/national-list-of-essential-medicines-nlem-2022/",
        "https://www.nppa.gov.in/en/national-list-of-essential-medicines-nlem-2022/",
    ]:
        try:
            r = client.get(page, timeout=12.0)
            if r.status_code != 200:
                continue
            for m in re.findall(r'href="([^"]*\.pdf)"', r.text, re.I):
                if "nlem" in m.lower() or "essential" in m.lower():
                    url = m if m.startswith("http") else f"https://www.nppa.gov.in/{m.lstrip('/')}"
                    found.append({"name": Path(url.split("?")[0]).name or "NLEM_2022.pdf", "url": url})
            if found:
                break
        except Exception as exc:
            print(f"  NLEM probe {page}: {exc}", flush=True)
    return found[:3]


def discover_icmr_pdfs(client: httpx.Client) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    for page in ["https://stw.icmr.org.in/", "https://www.icmr.gov.in/standard-treatment-workflows-stws"]:
        try:
            r = client.get(page, timeout=12.0)
            if r.status_code != 200:
                continue
            for m in re.findall(r'href="([^"]+\.pdf)"', r.text, re.I):
                low = m.lower()
                if any(k in low for k in ("diabetes", "hypertension", "anaemia", "anemia", "stw", "thyroid", "kidney", "liver", "cardio")):
                    url = m if m.startswith("http") else f"https://stw.icmr.org.in/{m.lstrip('/')}"
                    found.append({"name": Path(url.split("?")[0]).name, "url": url})
        except Exception as exc:
            print(f"  ICMR probe {page}: {exc}", flush=True)
    # Deduplicate by URL
    seen = set()
    uniq = []
    for item in found:
        if item["url"] not in seen:
            seen.add(item["url"])
            uniq.append(item)
    return uniq[:10]


def main() -> int:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    manifest: Dict[str, Any] = {
        "updated_at": now_iso(),
        "free_gb_before": round(free_gb(MK_ROOT), 2),
        "datasets": {},
    }
    status_map: Dict[str, Any] = {}
    if STATUS_PATH.exists():
        try:
            status_map = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            status_map = {}

    timeout = httpx.Timeout(60.0, connect=15.0, read=60.0)
    with httpx.Client(follow_redirects=True, timeout=timeout, headers=HEADERS) as client:
        for ds in registry["datasets"]:
            ds_id = ds["id"]
            cat = ds["primary_category"]
            ds_dir = RAW_ROOT / cat / ds_id
            print(f"\n=== [{ds_id}] {ds['name']} (access={ds['access']}) ===", flush=True)

            files_spec: List[Dict[str, Any]] = list(ds.get("files") or [])

            if ds_id == "who_guidelines" and ds.get("dspace_handles"):
                files_spec.extend(discover_who_iris_files(client, ds["dspace_handles"]))
            elif ds_id == "drugcentral":
                dc_2023 = discover_drugcentral_latest(client)
                if dc_2023:
                    print(f"  Discovered {len(dc_2023)} DrugCentral 2023 files", flush=True)
                    files_spec = dc_2023
            elif ds_id == "nlem_india":
                files_spec.extend(discover_nlem_pdfs(client))
            elif ds_id == "icmr_guidelines":
                files_spec.extend(discover_icmr_pdfs(client))

            results: List[Dict[str, Any]] = []
            if not files_spec:
                state = "awaiting_authorization" if ds["access"] == "restricted" else "unavailable_portal_only"
                print(f"  [{state}] {ds.get('official_page')}", flush=True)
            else:
                for fspec in files_spec:
                    dest = ds_dir / fspec["name"]
                    res = download_file_resumable(
                        client,
                        fspec["url"],
                        dest,
                        max_mb=fspec.get("max_mb"),
                    )
                    if fspec.get("optional"):
                        res["optional"] = True
                    results.append(res)

                # Verify checksums against official SHA256SUMS.txt if downloaded
                sum_files = [p for p in ds_dir.glob("*SHA256SUMS.txt")]
                if sum_files:
                    expected_map: Dict[str, str] = {}
                    for sf in sum_files:
                        expected_map.update(parse_sha256sums(sf))
                    for r in results:
                        if r.get("sha256"):
                            orig_key = r["name"].removeprefix("demo_")
                            exp = expected_map.get(r["name"]) or expected_map.get(orig_key)
                            if exp:
                                r["checksum_verified"] = (r["sha256"].lower() == exp)
                                if not r["checksum_verified"]:
                                    print(f"  WARNING checksum mismatch for {r['name']}", flush=True)

                ok_count = sum(1 for r in results if r["status"] in ("downloaded", "cached"))
                req_total = sum(1 for r in results if not r.get("optional"))
                req_ok = sum(1 for r in results if not r.get("optional") and r["status"] in ("downloaded", "cached"))
                if ds["access"] == "restricted":
                    state = "awaiting_authorization" if ok_count == 0 else "agreement_downloaded_awaiting_authorization"
                elif ds["access"] == "restricted_with_open_demo":
                    state = "demo_downloaded_full_awaiting_authorization" if ok_count > 0 else "awaiting_authorization"
                elif ds["access"] == "public_partial_large_signals":
                    state = "partial_metadata_downloaded" if ok_count > 0 else "awaiting_authorization_or_unavailable"
                elif req_ok > 0 and req_ok == req_total:
                    state = "downloaded"
                elif ok_count > 0:
                    state = "partial_downloaded"
                else:
                    state = "error_or_unavailable"

            total_bytes = sum(r.get("size_bytes", 0) for r in results if r.get("status") in ("downloaded", "cached"))
            manifest["datasets"][ds_id] = {
                "name": ds["name"],
                "categories": ds["categories"],
                "primary_category": cat,
                "access": ds["access"],
                "version": ds["version"],
                "official_page": ds["official_page"],
                "license": ds["license"],
                "download_status": state,
                "total_bytes": total_bytes,
                "files": results,
            }
            prev = status_map.get(ds_id, {})
            status_map[ds_id] = {
                **prev,
                "id": ds_id,
                "name": ds["name"],
                "categories": ds["categories"],
                "primary_category": cat,
                "access": ds["access"],
                "downloaded": state in ("downloaded", "partial_downloaded", "partial_metadata_downloaded", "demo_downloaded_full_awaiting_authorization"),
                "download_status": state,
                "raw_bytes": total_bytes,
                "access_instructions": ds.get("access_instructions", ""),
                "updated_at": now_iso(),
            }

    manifest["free_gb_after"] = round(free_gb(MK_ROOT), 2)
    manifest["total_downloaded_bytes"] = sum(d["total_bytes"] for d in manifest["datasets"].values())
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    STATUS_PATH.write_text(json.dumps(status_map, indent=2), encoding="utf-8")
    print(f"\n=== DOWNLOAD SUMMARY === total={manifest['total_downloaded_bytes']/1048576:.2f} MB | free_after={manifest['free_gb_after']} GB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
