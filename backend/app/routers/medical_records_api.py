"""Medical Records Hub API: Wound Progress Tracking, Record Folders, Document Metadata Editing, and Medicine Analysis."""

from __future__ import annotations

import json
import logging
import re
import secrets
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.db.sqlite_db import now_iso, sqlite_db
from app.services.rag import reindex_patient_document_from_db
from app.services.security import (
    check_patient_access,
    get_current_user,
    get_media_user,
    log_audit,
    resolve_patient_id_for_user,
    sanitize_text,
)

router = APIRouter(prefix="/api/records", tags=["medical-records"])

DEFAULT_PATIENT_ID = "PT-SR-0042"
RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime_data"
WOUND_PHOTO_DIR = RUNTIME_DIR / "wound_photos"
MED_PHOTO_DIR = RUNTIME_DIR / "medicine_photos"
ABOUT_PHOTO_DIR = RUNTIME_DIR / "about_photos"
WOUND_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
MED_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
ABOUT_PHOTO_DIR.mkdir(parents=True, exist_ok=True)


def _inspect_wound_image(image_bytes: bytes, prev_path: Optional[Path] = None) -> str:
    """Compute non-diagnostic visual observation (resolution, brightness, color tone, and change vs previous)."""
    try:
        from PIL import Image, ImageStat  # type: ignore

        img = Image.open(BytesIO(image_bytes)).convert("RGB")
        w, h = img.size
        stat = ImageStat.Stat(img)
        r_mean, g_mean, b_mean = [round(v, 1) for v in stat.mean]
        brightness = round((r_mean + g_mean + b_mean) / 3.0, 1)
        quality_note = (
            "Low brightness — retake in brighter, even lighting for clearer comparison."
            if brightness < 55
            else "Very bright/overexposed — avoid direct glare."
            if brightness > 220
            else "Adequate lighting for visual tracking."
        )
        obs = f"Resolution {w}x{h}px; mean RGB ({r_mean}, {g_mean}, {b_mean}); {quality_note}"

        if prev_path and prev_path.exists():
            prev = Image.open(prev_path).convert("RGB").resize((128, 128))
            curr = img.resize((128, 128))
            p_stat = ImageStat.Stat(prev)
            c_stat = ImageStat.Stat(curr)
            dr = round(c_stat.mean[0] - p_stat.mean[0], 1)
            db = round(c_stat.mean[2] - p_stat.mean[2], 1)
            obs += f" | Visual delta vs prior photo: redness channel {dr:+.1f}, blue channel {db:+.1f} (informational visual shift only, not a clinical diagnosis)."
        return obs
    except Exception:
        return "Photograph saved. Automated pixel comparison unavailable; compare visually side-by-side."


# ---------------------------------------------------------------------------
# 1. WOUND PROGRESS TRACKING
# ---------------------------------------------------------------------------


@router.get("/wounds")
def list_wounds(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    with sqlite_db.connect() as conn:
        cases = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM wound_cases WHERE patient_id=? ORDER BY updated_at DESC",
                (resolved_pid,),
            ).fetchall()
        ]
        for c in cases:
            c["entries"] = [
                dict(e)
                for e in conn.execute(
                    "SELECT * FROM wound_entries WHERE wound_id=? AND patient_id=? ORDER BY captured_at ASC",
                    (c["id"], resolved_pid),
                ).fetchall()
            ]
    return {"wounds": cases}


@router.post("/wounds")
async def create_wound_case(
    title: str = Form(..., min_length=2, max_length=140),
    body_location: str = Form(..., min_length=2, max_length=100),
    start_date: str = Form(...),
    cause: str = Form(default=""),
    initial_notes: str = Form(default=""),
    patient_id: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    wound_id = f"wnd-{secrets.token_hex(4)}"
    ts = now_iso()

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO wound_cases VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                wound_id,
                resolved_pid,
                sanitize_text(title, 140),
                sanitize_text(body_location, 100),
                sanitize_text(start_date, 24),
                sanitize_text(cause, 200),
                sanitize_text(initial_notes, 400),
                "Active",
                ts,
                ts,
            ),
        )

        if file and file.filename:
            data = await file.read()
            if len(data) > 15 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="Wound photo must be under 15 MB.")
            ext = Path(file.filename).suffix.lower() or ".jpg"
            if ext not in (".png", ".jpg", ".jpeg", ".webp"):
                ext = ".jpg"
            fname = f"{wound_id}_{secrets.token_hex(5)}{ext}"
            (WOUND_PHOTO_DIR / fname).write_bytes(data)
            visual_summary = _inspect_wound_image(data)
            conn.execute(
                "INSERT INTO wound_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    f"went-{secrets.token_hex(5)}",
                    wound_id,
                    resolved_pid,
                    f"/api/records/wounds/photo/{fname}",
                    ts,
                    sanitize_text(initial_notes, 400) or "Initial wound photograph",
                    None,
                    "Initial baseline",
                    "",
                    visual_summary,
                    ts,
                ),
            )
    log_audit(user["sub"], user["role"], "create_wound_case", "wound_cases", wound_id, resolved_pid, "allowed")
    return list_wounds(patient_id=resolved_pid, user=user)


@router.post("/wounds/{wound_id}/entries")
async def add_wound_entry(
    wound_id: str,
    file: UploadFile = File(...),
    notes: str = Form(default=""),
    pain_rating: Optional[int] = Form(default=None),
    reported_changes: str = Form(default=""),
    measurement_text: str = Form(default=""),
    captured_at: str = Form(default=""),
    patient_id: Optional[str] = Form(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Wound photo must be under 15 MB.")
    ext = Path(file.filename or "photo.jpg").suffix.lower() or ".jpg"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".jpg"
    fname = f"{wound_id}_{secrets.token_hex(5)}{ext}"
    dest = WOUND_PHOTO_DIR / fname
    dest.write_bytes(data)

    ts = sanitize_text(captured_at, 40) or now_iso()
    with sqlite_db.connect() as conn:
        case_row = conn.execute("SELECT id FROM wound_cases WHERE id=? AND patient_id=?", (wound_id, resolved_pid)).fetchone()
        if not case_row:
            raise HTTPException(status_code=404, detail="Wound tracking case not found.")
        prev_row = conn.execute(
            "SELECT photo_url FROM wound_entries WHERE wound_id=? ORDER BY captured_at DESC LIMIT 1",
            (wound_id,),
        ).fetchone()
        prev_path = None
        if prev_row and prev_row["photo_url"]:
            prev_path = WOUND_PHOTO_DIR / Path(prev_row["photo_url"]).name
        visual_summary = _inspect_wound_image(data, prev_path)

        conn.execute(
            "INSERT INTO wound_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                f"went-{secrets.token_hex(5)}",
                wound_id,
                resolved_pid,
                f"/api/records/wounds/photo/{fname}",
                ts,
                sanitize_text(notes, 400),
                pain_rating,
                sanitize_text(reported_changes, 300),
                sanitize_text(measurement_text, 100),
                visual_summary,
                now_iso(),
            ),
        )
        conn.execute("UPDATE wound_cases SET updated_at=? WHERE id=?", (now_iso(), wound_id))
    return list_wounds(patient_id=resolved_pid, user=user)


@router.get("/wounds/photo/{filename}")
def get_wound_photo(filename: str, user: Dict[str, str] = Depends(get_media_user)) -> FileResponse:
    safe_name = Path(filename).name
    photo_url = f"/api/records/wounds/photo/{safe_name}"
    with sqlite_db.connect() as conn:
        row = conn.execute(
            """
            SELECT wc.patient_id
            FROM wound_entries we
            JOIN wound_cases wc ON wc.id = we.wound_id
            WHERE we.photo_url = ?
            LIMIT 1
            """,
            (photo_url,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Wound photo not found.")
    check_patient_access(user, row["patient_id"], mode="read")
    target = (WOUND_PHOTO_DIR / safe_name).resolve()
    if not target.is_relative_to(WOUND_PHOTO_DIR.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="Wound photo not found.")
    return FileResponse(str(target))


@router.delete("/wounds/{wound_id}")
def delete_wound_case(
    wound_id: str,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    photo_names: List[str] = []
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT id FROM wound_cases WHERE id=? AND patient_id=?", (wound_id, resolved_pid)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Wound tracking case not found.")
        for e in conn.execute("SELECT photo_url FROM wound_entries WHERE wound_id=? AND patient_id=?", (wound_id, resolved_pid)).fetchall():
            if e["photo_url"]:
                photo_names.append(Path(str(e["photo_url"])).name)
        conn.execute("DELETE FROM wound_entries WHERE wound_id=? AND patient_id=?", (wound_id, resolved_pid))
        conn.execute("DELETE FROM wound_cases WHERE id=? AND patient_id=?", (wound_id, resolved_pid))
    for pname in photo_names:
        target = (WOUND_PHOTO_DIR / pname).resolve()
        if target.is_relative_to(WOUND_PHOTO_DIR.resolve()):
            target.unlink(missing_ok=True)
    log_audit(user["sub"], user["role"], "delete_wound_case", "wound_cases", wound_id, resolved_pid, "allowed")
    return list_wounds(patient_id=resolved_pid, user=user)


@router.get("/wounds/{wound_id}/report")
def download_wound_report(
    wound_id: str,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_media_user),
) -> PlainTextResponse:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    with sqlite_db.connect() as conn:
        case = conn.execute("SELECT * FROM wound_cases WHERE id=? AND patient_id=?", (wound_id, resolved_pid)).fetchone()
        if not case:
            raise HTTPException(status_code=404, detail="Wound case not found.")
        entries = conn.execute(
            "SELECT * FROM wound_entries WHERE wound_id=? ORDER BY captured_at ASC",
            (wound_id,),
        ).fetchall()

    lines = [
        f"Inochi — Wound Progress Report ({case['id']})",
        f"Title: {case['title']}",
        f"Body Location: {case['body_location']}",
        f"Start Date: {case['start_date']}",
        f"Cause: {case['cause'] or 'Not specified'}",
        f"Initial Notes: {case['initial_notes'] or '—'}",
        "",
        "DISCLAIMER: Visual wound comparisons are informational only and NOT a medical diagnosis or substitute for clinician assessment.",
        "",
        "Timeline Entries:",
    ]
    for idx, e in enumerate(entries, start=1):
        lines.append(
            f"Day/Entry {idx} ({e['captured_at']}): Notes='{e['notes']}' | Pain={e['pain_rating'] if e['pain_rating'] is not None else '—'} | Changes='{e['reported_changes']}' | Visual='{e['visual_summary']}'"
        )
    return PlainTextResponse(
        "\n".join(lines),
        headers={"Content-Disposition": f'attachment; filename="wound-report-{wound_id}.txt"'},
    )


# ---------------------------------------------------------------------------
# 2. RECORD FOLDERS & DOCUMENT ORGANIZE / EDIT METADATA
# ---------------------------------------------------------------------------


class FolderIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


class DocumentMetaPatchIn(BaseModel):
    file_name: Optional[str] = Field(default=None, min_length=1, max_length=180)
    category: Optional[str] = Field(default=None, max_length=60)
    summary: Optional[str] = Field(default=None, max_length=1000)


@router.get("/folders")
def list_folders(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    with sqlite_db.connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute("SELECT * FROM record_folders WHERE patient_id=? ORDER BY created_at ASC", (resolved_pid,)).fetchall()
        ]
    return {"folders": rows}


@router.post("/folders")
def create_folder(
    payload: FolderIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    clean_name = sanitize_text(payload.name, 60)
    if not clean_name:
        raise HTTPException(status_code=400, detail="Folder name is required.")
    reserved = {
        "all records", "medical document", "medical documents", "lab report", "lab reports",
        "prescription", "prescriptions", "medicine", "medicines", "medicine photo",
        "medical history", "wound progress", "other", "other records", "auto-detect",
    }
    if clean_name.lower() in reserved:
        raise HTTPException(status_code=400, detail=f'"{clean_name}" is already a built-in folder.')
    with sqlite_db.connect() as conn:
        dup = conn.execute(
            "SELECT id FROM record_folders WHERE patient_id=? AND LOWER(name)=LOWER(?)",
            (resolved_pid, clean_name),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail=f'Folder "{clean_name}" already exists.')
        fid = f"fld-{secrets.token_hex(4)}"
        conn.execute("INSERT INTO record_folders VALUES (?,?,?,?)", (fid, resolved_pid, clean_name, now_iso()))
    return list_folders(patient_id=resolved_pid, user=user)


@router.delete("/folders/{folder_id}")
def delete_folder(
    folder_id: str,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT id, name FROM record_folders WHERE id=? AND patient_id=?",
            (folder_id, resolved_pid),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Folder not found.")
        # Preserve any documents inside the deleted custom folder by returning them to Medical Document
        conn.execute(
            "UPDATE medical_documents SET category='Medical Document' WHERE patient_id=? AND LOWER(category)=LOWER(?)",
            (resolved_pid, row["name"]),
        )
        conn.execute("DELETE FROM record_folders WHERE id=? AND patient_id=?", (folder_id, resolved_pid))
    log_audit(user["sub"], user["role"], "delete_record_folder", "record_folders", folder_id, resolved_pid, "allowed")
    return list_folders(patient_id=resolved_pid, user=user)


@router.patch("/documents/{doc_id}")
def patch_document_metadata(
    doc_id: str,
    payload: DocumentMetaPatchIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    target_cat = sanitize_text(payload.category, 60) if payload.category is not None else None
    move_to_wound = False
    raw_bytes = b""
    old_path = ""
    file_name = ""

    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT id, file_name, mime_type, storage_object_path FROM medical_documents WHERE id=? AND patient_id=?",
            (doc_id, resolved_pid),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Document not found.")

        old_path = str(row["storage_object_path"] or "")
        file_name = str(payload.file_name or row["file_name"] or "wound.jpg")
        is_image = str(row["mime_type"] or "").lower().startswith("image/") or Path(file_name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        if target_cat and target_cat.lower() == "wound progress" and is_image and old_path and Path(old_path).exists():
            raw_bytes = Path(old_path).read_bytes()
            conn.execute("DELETE FROM document_extractions WHERE document_id=? AND patient_id=?", (doc_id, resolved_pid))
            conn.execute("DELETE FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid))
            move_to_wound = True
        else:
            if payload.file_name is not None:
                conn.execute("UPDATE medical_documents SET file_name=? WHERE id=?", (sanitize_text(payload.file_name, 180), doc_id))
            if target_cat is not None:
                conn.execute("UPDATE medical_documents SET category=? WHERE id=?", (target_cat, doc_id))
            if payload.summary is not None:
                conn.execute(
                    "UPDATE document_extractions SET summary=? WHERE document_id=? AND patient_id=?",
                    (sanitize_text(payload.summary, 1000), doc_id, resolved_pid),
                )

    if move_to_wound:
        Path(old_path).unlink(missing_ok=True)
        try:
            from app.services.rag import rag_service

            rag_service.delete_document_vectors(resolved_pid, doc_id)
        except Exception:
            pass
        from app.routers.api import _create_wound_record_from_image
        from app.services.document_processor import classify_image_with_local_vision

        vmeta = classify_image_with_local_vision(raw_bytes, "", file_name) or {}
        if not vmeta.get("title"):
            vmeta["title"] = Path(file_name).stem or "Wound Photo"
        wound_info = _create_wound_record_from_image(
            patient_id=resolved_pid,
            user=user,
            filename=file_name,
            data=raw_bytes,
            vision_meta=vmeta,
        )
        return {"updated": doc_id, "routed_to": "wound_progress", "wound_id": wound_info["wound_id"], "wound": wound_info}

    try:
        reindex_patient_document_from_db(resolved_pid, doc_id)
    except Exception as exc:
        logging.getLogger("subrosa.records").warning("RAG reindex skipped after metadata patch (%s): %s", doc_id, exc)
    return {"updated": doc_id, "category": target_cat}


# ---------------------------------------------------------------------------
# 3. MEDICINE PACKAGE ANALYSIS (OCR + CATALOG MATCHING)
# ---------------------------------------------------------------------------


@router.post("/medicine-analyze")
async def analyze_medicine_package(
    query_name: str = Form(default=""),
    document_id: str = Form(default=""),
    patient_id: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    extracted_text = ""
    photo_url = ""
    expiry_match = ""
    ocr_target: Optional[Path] = None

    if file and file.filename:
        data = await file.read()
        ext = Path(file.filename).suffix.lower() or ".jpg"
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            ext = ".jpg"
        fname = f"med_{secrets.token_hex(6)}{ext}"
        dest = MED_PHOTO_DIR / fname
        dest.write_bytes(data)
        photo_url = f"/api/records/medicine-photo/{fname}"
        ocr_target = dest
    elif document_id:
        with sqlite_db.connect() as conn:
            doc = conn.execute(
                "SELECT storage_object_path FROM medical_documents WHERE id=? AND patient_id=?",
                (document_id, resolved_pid),
            ).fetchone()
            ext_row = conn.execute(
                "SELECT extracted_text FROM document_extractions WHERE document_id=? AND patient_id=?",
                (document_id, resolved_pid),
            ).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        photo_url = f"/api/documents/{document_id}/file"
        if ext_row and (ext_row["extracted_text"] or "").strip():
            extracted_text = str(ext_row["extracted_text"]).strip()
        elif doc["storage_object_path"] and Path(doc["storage_object_path"]).exists():
            ocr_target = Path(doc["storage_object_path"])

    if ocr_target is not None and not extracted_text:
        try:
            from app.services.prescription_scanner.ocr_engine import run_ocr

            ocr_res = run_ocr(str(ocr_target))
            extracted_text = (ocr_res.full_text or "").strip()
        except Exception as exc:
            logging.getLogger("subrosa.records").warning("medicine_ocr_failed err=%s", exc)
            extracted_text = ""

    search_blob = f"{query_name} {extracted_text}".strip()
    m_exp = re.search(r"(?:EXP(?:\s*\.?\s*DATE)?|EXPIRY(?:\s*DATE)?|USE\s*BY)[:.\s]*([0-9]{2}[/\-][0-9]{2,4}|[A-Z]{3}[-\s][0-9]{2,4})", search_blob, re.IGNORECASE)
    if m_exp:
        expiry_match = m_exp.group(1)

    matched = None
    confidence = "uncertain"
    with sqlite_db.connect() as conn:
        catalog = [dict(r) for r in conn.execute("SELECT * FROM medicine_catalog").fetchall()]
    low = search_blob.lower()
    low_compact = re.sub(r"[^a-z0-9]", "", low)
    for item in catalog:
        gname = (item.get("generic_name") or "").lower()
        brands = [b.lower() for b in json.loads(item.get("brand_names_json") or "[]")]
        if gname and (gname in low or re.sub(r"[^a-z0-9]", "", gname) in low_compact):
            matched = item
            confidence = "high"
            break
        if any(b and (b in low or re.sub(r"[^a-z0-9]", "", b) in low_compact) for b in brands):
            matched = item
            confidence = "high"
            break
    if matched is None and low:
        from difflib import SequenceMatcher

        tokens = [t for t in re.findall(r"[a-z]{4,}", low)]
        best_ratio = 0.0
        for item in catalog:
            candidates = [(item.get("generic_name") or "").lower()] + [b.lower() for b in json.loads(item.get("brand_names_json") or "[]")]
            for cand in candidates:
                if not cand:
                    continue
                for tok in tokens:
                    ratio = SequenceMatcher(None, tok, cand.split()[0]).ratio()
                    if ratio > best_ratio:
                        best_ratio = ratio
                        if ratio >= 0.84:
                            matched = item
                            confidence = "medium"

    if matched:
        return {
            "confidence": confidence,
            "photo_url": photo_url,
            "extracted_text": extracted_text,
            "expiry_date": expiry_match or "Not clearly readable",
            "medicine": {
                "generic_name": matched["generic_name"],
                "brand_names": json.loads(matched.get("brand_names_json") or "[]"),
                "strengths": json.loads(matched.get("strengths_json") or "[]"),
                "formulations": json.loads(matched.get("formulations_json") or "[]"),
                "routes": json.loads(matched.get("routes_json") or "[]"),
                "drug_class": matched.get("drug_class") or "",
                "plain_summary": matched.get("plain_summary_en") or "",
                "side_effects": json.loads(matched.get("common_side_effects_json") or "[]"),
                "warnings": json.loads(matched.get("warnings_json") or "[]"),
                "source_reference": matched.get("source_reference") or "Inochi Medicine Catalog",
            },
            "safety_note": "General medicine reference only. Confirm your prescribed dose with your clinician before setting a reminder.",
        }

    return {
        "confidence": "uncertain",
        "photo_url": photo_url,
        "extracted_text": extracted_text,
        "expiry_date": expiry_match or "Not clearly readable",
        "medicine": None,
        "safety_note": "Could not confidently identify this medicine from the image or text. Please enter the exact medicine name from your prescription or consult a pharmacist.",
    }


@router.get("/medicine-photo/{filename}")
def get_medicine_photo(filename: str, user: Dict[str, str] = Depends(get_media_user)) -> FileResponse:
    safe_name = Path(filename).name
    target = (MED_PHOTO_DIR / safe_name).resolve()
    if not target.is_relative_to(MED_PHOTO_DIR.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="Medicine photo not found.")
    return FileResponse(str(target))


# ---------------------------------------------------------------------------
# 4. ABOUT & SAFETY CENTRE — EDITABLE TEAM & MVGR PANEL CONFIG
# ---------------------------------------------------------------------------

DEFAULT_ABOUT_MEMBERS = [
    {"id": "tm-1", "name": "SONU SIRAJ", "role": "Team Lead", "photo_url": ""},
    {"id": "tm-2", "name": "Akshay", "role": "Backend & Security", "photo_url": ""},
    {"id": "tm-3", "name": "Pranav", "role": "UI / Frontend", "photo_url": ""},
    {"id": "tm-4", "name": "Jashu", "role": "Medical RAG & Knowledge Base", "photo_url": ""},
]

DEFAULT_ENDING_INFO = (
    "Developed at MVGR College of Engineering as a Student Healthcare Innovation Prototype (Inochi v1.0). "
    "Built to help patients organize personal health records, understand lab reports, track wound progress, "
    "and prepare structured summaries for qualified clinician evaluation—never as a substitute for professional medical care."
)


class AboutMemberIn(BaseModel):
    id: str
    name: str = Field(..., min_length=1, max_length=80)
    role: str = Field(..., min_length=1, max_length=100)
    photo_url: str = Field(default="", max_length=300)


class AboutConfigIn(BaseModel):
    team_title: str = Field(default="A Project Work by Inochi Team", max_length=120)
    institution: str = Field(default="MVGR College of Engineering", max_length=140)
    mvgr_photo_url: str = Field(default="", max_length=300)
    ending_info: str = Field(default=DEFAULT_ENDING_INFO, max_length=1000)
    members: List[AboutMemberIn] = Field(default_factory=list)


@router.get("/about-config")
def get_about_config() -> dict:
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT * FROM about_team_config WHERE id='default'").fetchone()
        if not row:
            return {
                "team_title": "A Project Work by Inochi Team",
                "institution": "MVGR College of Engineering",
                "mvgr_photo_url": "",
                "ending_info": DEFAULT_ENDING_INFO,
                "members": DEFAULT_ABOUT_MEMBERS,
            }
        return {
            "team_title": row["team_title"],
            "institution": row["institution"],
            "mvgr_photo_url": row["mvgr_photo_url"] or "",
            "ending_info": row["ending_info"] or DEFAULT_ENDING_INFO,
            "members": json.loads(row["members_json"] or "[]") or DEFAULT_ABOUT_MEMBERS,
        }


@router.put("/about-config")
def update_about_config(payload: AboutConfigIn) -> dict:
    ts = now_iso()
    members_data = [m.model_dump() for m in payload.members] or DEFAULT_ABOUT_MEMBERS
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO about_team_config (id, team_title, institution, mvgr_photo_url, ending_info, members_json, updated_at)
               VALUES ('default', ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 team_title=excluded.team_title,
                 institution=excluded.institution,
                 mvgr_photo_url=excluded.mvgr_photo_url,
                 ending_info=excluded.ending_info,
                 members_json=excluded.members_json,
                 updated_at=excluded.updated_at""",
            (
                sanitize_text(payload.team_title, 120),
                sanitize_text(payload.institution, 140),
                sanitize_text(payload.mvgr_photo_url, 300),
                sanitize_text(payload.ending_info, 1000),
                json.dumps(members_data),
                ts,
            ),
        )
    return get_about_config()


@router.post("/about-photo")
async def upload_about_photo(
    target_key: str = Form(...),
    file: UploadFile = File(...),
) -> dict:
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Photo must be under 5 MB.")
    ext = Path(file.filename or "photo.jpg").suffix.lower() or ".jpg"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".jpg"
    safe_key = re.sub(r"[^a-zA-Z0-9_-]", "", target_key)[:32] or "photo"
    fname = f"{safe_key}_{secrets.token_hex(5)}{ext}"
    (ABOUT_PHOTO_DIR / fname).write_bytes(data)
    photo_url = f"/api/records/about-photo/{fname}"

    cfg = get_about_config()
    if safe_key == "mvgr":
        cfg["mvgr_photo_url"] = photo_url
    else:
        for m in cfg["members"]:
            if m["id"] == safe_key:
                m["photo_url"] = photo_url
                break
    update_about_config(
        AboutConfigIn(
            team_title=cfg["team_title"],
            institution=cfg["institution"],
            mvgr_photo_url=cfg["mvgr_photo_url"],
            ending_info=cfg["ending_info"],
            members=[AboutMemberIn(**m) for m in cfg["members"]],
        )
    )
    return {"photo_url": photo_url, "config": get_about_config()}


@router.get("/about-photo/{filename}")
def get_about_photo(filename: str) -> FileResponse:
    target = ABOUT_PHOTO_DIR / Path(filename).name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Photo not found.")
    return FileResponse(str(target))
