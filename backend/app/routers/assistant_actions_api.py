"""Controlled Tool & Action APIs for SUB ROSA Intelligent Health Assistant."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.db.sqlite_db import sqlite_db
from app.services.assistant_actions import (
    apply_pending_action,
    build_health_summary,
    cancel_pending_action,
    list_pending_actions,
    propose_wound_entry_action,
)
from app.services.document_processor import process_document_bytes
from app.services.security import (
    check_patient_access,
    get_current_user,
    get_media_user,
    log_audit,
    resolve_patient_id_for_user,
)

router = APIRouter(prefix="/api/assistant", tags=["assistant-actions"])

DEFAULT_PATIENT_ID = "PT-SR-0042"
RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime_data"
ASSISTANT_ATTACH_DIR = RUNTIME_DIR / "assistant_attachments"
ASSISTANT_ATTACH_DIR.mkdir(parents=True, exist_ok=True)


class ApplyActionIn(BaseModel):
    override_proposed: Optional[Dict[str, Any]] = None


@router.get("/actions/pending")
def get_pending_actions(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    return {"actions": list_pending_actions(resolved_pid, user)}


@router.post("/actions/{action_id}/apply")
def apply_action_endpoint(
    action_id: str,
    payload: Optional[ApplyActionIn] = None,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    return apply_pending_action(action_id, resolved_pid, user, override_proposed=payload.override_proposed if payload else None)


@router.post("/actions/{action_id}/cancel")
def cancel_action_endpoint(
    action_id: str,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    return cancel_pending_action(action_id, resolved_pid, user)


@router.get("/summary")
def get_health_summary(
    period: str = "weekly",
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    return build_health_summary(resolved_pid, user, period=period)


@router.get("/attachments/{filename}")
def get_assistant_attachment(filename: str, user: Dict[str, str] = Depends(get_media_user)) -> FileResponse:
    safe_name = Path(filename).name
    target = (ASSISTANT_ATTACH_DIR / safe_name).resolve()
    if not target.is_relative_to(ASSISTANT_ATTACH_DIR.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found.")
    return FileResponse(str(target))


@router.post("/analyze-attachment")
async def analyze_assistant_attachment(
    record_type: str = Form(default="Auto"),
    patient_id: Optional[str] = Form(default=None),
    conversation_id: str = Form(default=""),
    file: UploadFile = File(...),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """
    Analyze an image or PDF attached inside Health Assistant using existing OCR/catalog pipelines.
    Never diagnoses wounds or prescribes medicines; specialist medical image AI is disclosed as unavailable.
    """
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    data = await file.read()
    if not data or len(data) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Attachment must be non-empty and under 15 MB.")
    ext = Path(file.filename or "upload.jpg").suffix.lower()
    if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="Unsupported file format. Use PDF, PNG, JPG, or WEBP.")

    fname = f"att_{secrets.token_hex(6)}{ext}"
    dest = ASSISTANT_ATTACH_DIR / fname
    dest.write_bytes(data)

    rtype = (record_type or "Auto").strip()
    if rtype.lower().startswith("wound"):
        photo_url = f"/api/assistant/attachments/{fname}"
        pending_action = propose_wound_entry_action(
            patient_id=resolved_pid,
            user=user,
            photo_url=photo_url,
            filename=file.filename or fname,
            conversation_id=conversation_id,
        )
        return {
            "record_type": "Wound Progress",
            "filename": file.filename,
            "photo_url": photo_url,
            "extracted_text": "",
            "image_ai_available": False,
            "pending_action": pending_action,
            "summary": (
                "Wound photograph captured. Specialist automated wound diagnostic AI is currently not configured, "
                "so I cannot evaluate infection or healing stage automatically. Approve below to save this dated "
                "photograph into your Wound Progress record."
            ),
            "safety_note": "Do not apply antibiotics or treatments without consulting a clinician.",
        }

    extracted_text = ""
    ocr_engine = "none"
    if ext != ".pdf":
        try:
            from app.services.prescription_scanner.ocr_engine import run_ocr

            ocr_res = run_ocr(str(dest))
            if ocr_res.full_text.strip():
                extracted_text = ocr_res.full_text.strip()
                ocr_engine = "paddleocr"
        except Exception:
            pass

    if not extracted_text:
        doc_res = process_document_bytes(file.filename or fname, file.content_type or "application/octet-stream", data)
        extracted_text = str(doc_res.get("extracted_text") or "").strip()
        ocr_engine = str(doc_res.get("ocr_engine") or ocr_engine or "document-processor")

    matched_med = None
    if extracted_text:
        with sqlite_db.connect() as conn:
            for item in conn.execute("SELECT generic_name, plain_summary_en, source_reference FROM medicine_catalog").fetchall():
                if (item["generic_name"] or "").lower() in extracted_text.lower():
                    matched_med = dict(item)
                    break

    log_audit(user["sub"], user["role"], "analyze_attachment", "medical_documents", fname, patient_id, "allowed")
    return {
        "record_type": rtype,
        "filename": file.filename,
        "ocr_engine": ocr_engine,
        "extracted_text": extracted_text,
        "matched_medicine": matched_med,
        "clarity_ok": bool(extracted_text),
        "summary": (
            f"Read {len(extracted_text)} characters from {file.filename} ({ocr_engine})."
            if extracted_text
            else f"Stored {file.filename}, but readable text could not be extracted automatically. Upload a sharper photo or digital PDF."
        ),
    }
