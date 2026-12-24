"""
Modality-Gated Medical Image Intelligence (Module F).

Follows MONAI Model Zoo & MedSAM discipline:
- Validates image format, size, corruption, and minimum resolution.
- Strips EXIF/metadata on saved copies and stores securely under patient directory.
- Enforces strict modality gating (skin_photo, retinal_photo, chest_xray).
- Exposes a transparent model registry; returns `not_configured` when specialist
  weights are not installed locally (never fabricates findings or probabilities).
- Persists assessment records in SQLite (`medical_image_assessments`).
"""

from __future__ import annotations

import io
import json
import secrets
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageStat

from app.db.sqlite_db import UPLOAD_DIR, now_iso, sqlite_db

SUPPORTED_MODALITIES: Dict[str, Dict[str, Any]] = {
    "skin_photo": {
        "model_id": "dermatology-lesion-classifier-slot",
        "version": "unconfigured",
        "label": "Dermatology / Skin Photograph",
        "intended_task": "Skin lesion triage support (not a general dermatology diagnosis)",
        "preprocessing": "RGB resize 224x224, EXIF stripped",
        "hardware": "CPU / GPU (PyTorch)",
        "license": "Pending model selection",
        "weight_location": "Not installed",
        "deployment_status": "not_configured",
        "note": "No validated dermatology classifier weights are loaded in this local environment.",
    },
    "retinal_photo": {
        "model_id": "retinal-dr-screening-slot",
        "version": "unconfigured",
        "label": "Fundus / Retinal Photograph",
        "intended_task": "Diabetic retinopathy screening support",
        "preprocessing": "RGB resize 512x512, EXIF stripped",
        "hardware": "CPU / GPU (PyTorch)",
        "license": "Pending model selection",
        "weight_location": "Not installed",
        "deployment_status": "not_configured",
        "note": "No validated retinal screening weights are loaded in this local environment.",
    },
    "chest_xray": {
        "model_id": "monai-cxr-classifier-slot",
        "version": "unconfigured",
        "label": "Chest X-Ray (CXR)",
        "intended_task": "Selected thoracic abnormality screening (not a general radiologist)",
        "preprocessing": "Grayscale/RGB normalize, EXIF stripped",
        "hardware": "GPU/MPS recommended (PyTorch + MONAI)",
        "license": "Pending MONAI bundle selection",
        "weight_location": "Not installed",
        "deployment_status": "not_configured",
        "note": "No validated MONAI Chest X-Ray bundle weights are loaded in this local environment.",
    },
}


def get_model_registry() -> Dict[str, Dict[str, Any]]:
    return SUPPORTED_MODALITIES


def inspect_medical_image(
    image_bytes: bytes,
    modality: str,
    filename: str = "",
    patient_id: str = "PT-SR-0042",
    persist: bool = True,
) -> Dict[str, Any]:
    if modality not in SUPPORTED_MODALITIES:
        return {
            "accepted": False,
            "error": f"Unsupported modality '{modality}'. Supported: {', '.join(sorted(SUPPORTED_MODALITIES))}.",
            "requires_clinician_review": True,
        }

    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.verify()
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        width, height = img.size
        fmt = img.format or "PNG"
    except Exception as exc:
        return {
            "accepted": False,
            "error": f"Invalid or corrupted image file: {exc}",
            "requires_clinician_review": True,
        }

    if width < 224 or height < 224:
        return {
            "accepted": False,
            "modality": modality,
            "resolution": f"{width}x{height}",
            "format": fmt,
            "error": "Image resolution is below minimum 224x224 required for clinical imaging review.",
            "requires_clinician_review": True,
        }

    # Basic quality telemetry (mean brightness & contrast)
    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    brightness = round(float(stat.mean[0]), 1)
    contrast = round(float(stat.stddev[0]), 1)
    quality = {
        "resolution": f"{width}x{height}",
        "brightness_mean": brightness,
        "contrast_stddev": contrast,
        "quality_ok": 20.0 <= brightness <= 240.0 and contrast >= 8.0,
    }

    mod_info = SUPPORTED_MODALITIES[modality]
    image_id = f"img-{secrets.token_hex(6)}"
    storage_path = ""
    if persist:
        safe_dir = Path(UPLOAD_DIR) / patient_id / "medical_images"
        safe_dir.mkdir(parents=True, exist_ok=True)
        dest = safe_dir / f"{image_id}.png"
        # Save RGB copy (strips EXIF / sensitive camera metadata)
        img.save(dest, format="PNG")
        storage_path = str(dest)

        with sqlite_db.connect() as conn:
            conn.execute(
                """
                INSERT INTO medical_image_assessments
                (image_id, patient_id, modality, model_id, model_version, processing_status, quality_json, findings_json, limitation_notice, requires_clinician_review, storage_path, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    image_id,
                    patient_id,
                    modality,
                    mod_info["model_id"],
                    mod_info["version"],
                    mod_info["deployment_status"],
                    json.dumps(quality),
                    "[]",
                    mod_info["note"],
                    1,
                    storage_path,
                    now_iso(),
                ),
            )

    return {
        "accepted": True,
        "image_id": image_id,
        "patient_id": patient_id,
        "filename": Path(filename).name if filename else "",
        "modality": modality,
        "modality_label": mod_info["label"],
        "intended_task": mod_info["intended_task"],
        "model_id": mod_info["model_id"],
        "model_version": mod_info["version"],
        "format": fmt,
        "resolution": f"{width}x{height}",
        "quality": quality,
        "model_status": mod_info["deployment_status"],
        "processing_status": mod_info["deployment_status"],
        "findings": [],
        "limitation_notice": mod_info["note"],
        "requires_clinician_review": True,
        "is_diagnosis": False,
        "assessment_timestamp": now_iso(),
    }


def list_image_assessments(patient_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            "SELECT image_id, patient_id, modality, model_id, model_version, processing_status, quality_json, findings_json, limitation_notice, requires_clinician_review, created_at FROM medical_image_assessments WHERE patient_id = ? ORDER BY created_at DESC LIMIT ?",
            (patient_id, limit),
        ).fetchall()
    return [
        {
            "image_id": r["image_id"],
            "patient_id": r["patient_id"],
            "modality": r["modality"],
            "model_id": r["model_id"],
            "model_version": r["model_version"],
            "processing_status": r["processing_status"],
            "quality": json.loads(r["quality_json"] or "{}"),
            "findings": json.loads(r["findings_json"] or "[]"),
            "limitation_notice": r["limitation_notice"],
            "requires_clinician_review": bool(r["requires_clinician_review"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]
