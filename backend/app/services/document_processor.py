"""
Document validation & extraction service (Phase C & D).

Preserves original uploaded files untouched and honestly reports extraction
capabilities (PDF stream parsing + Pillow image checks + optional Tesseract OCR).
"""

import base64
import io
import json
import logging
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageOps
from app.services.rag import extract_pdf_text_streams, extract_pdf_with_pypdf

logger = logging.getLogger(__name__)

VALID_RECORD_CATEGORIES = {
    "Wound Progress",
    "Medicine Photo",
    "Prescription",
    "Lab Report",
    "Medical History",
    "Medical Document",
}


def classify_image_with_local_vision(
    data: bytes,
    extracted_text: str = "",
    filename: str = "",
) -> Optional[Dict[str, str]]:
    """
    Classify medical photos locally using Ollama Vision (no external API key required).
    Used when OCR finds little/no text or text cues alone cannot distinguish the photo
    (e.g., wounds/skin injuries, medicine strips/bottles, handwritten notes).
    Returns {"category", "title", "body_location", "visual_observation"} or None on failure.
    """
    try:
        from app.config import settings

        base_url = str(getattr(settings, "ollama_base_url", "http://127.0.0.1:11434")).rstrip("/")
        model = str(getattr(settings, "ollama_vision_model", "") or "qwen3.5:latest").strip()

        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((768, 768), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        hint = (extracted_text or "").strip()[:300]
        prompt = (
            "Classify this uploaded image into EXACTLY ONE category from: "
            "Wound Progress, Medicine Photo, Prescription, Lab Report, Medical History, Medical Document.\n"
            "Rules:\n"
            "- Wound Progress: any photo showing skin injury, cut, abrasion, burn, scrape, rash, bruise, bleeding, stitch, swelling, or wound on a body part.\n"
            "- Medicine Photo: tablet strip, blister pack, pill bottle, medicine box, capsule, vial, inhaler, ointment tube, syrup bottle.\n"
            "- Prescription: doctor's prescription sheet/note with Rx or medication instructions.\n"
            "- Lab Report: blood test, pathology report, CBC, lab table, scan/imaging report.\n"
            "- Medical History: discharge summary, clinical consultation note, biopsy/diagnosis note.\n"
            "- Medical Document: any other health document or non-matching photo.\n"
            + (f"OCR text snippet (may be empty or noisy): {hint}\n" if hint else "")
            + "Reply ONLY with valid JSON: "
            '{"category":"...","title":"short neutral label max 6 words","body_location":"body part or empty","visual_observation":"one concise non-diagnostic sentence"}'
        )

        payload = {
            "model": model,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0.0, "num_predict": 160},
            "messages": [{"role": "user", "content": prompt, "images": [b64]}],
        }
        req = urllib.request.Request(
            f"{base_url}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = str((raw.get("message") or {}).get("content") or "").strip()
        if not content:
            return None
        parsed = json.loads(content)
        category = str(parsed.get("category") or "").strip()
        if category not in VALID_RECORD_CATEGORIES:
            return None
        return {
            "category": category,
            "title": re.sub(r"\s+", " ", str(parsed.get("title") or "")).strip()[:120],
            "body_location": re.sub(r"\s+", " ", str(parsed.get("body_location") or "")).strip()[:80],
            "visual_observation": re.sub(r"\s+", " ", str(parsed.get("visual_observation") or "")).strip()[:300],
        }
    except Exception as exc:
        logger.warning("local_vision_classify_failed file=%s err=%s", filename, exc)
        return None


def classify_document_category(extracted_text: str, filename: str = "") -> Tuple[str, str]:
    """
    Deterministically classify an uploaded health record into the right Inochi folder
    based on OCR/PDF text cues and filename hints.

    Returns (category, reason) where category is one of:
      "Prescription" | "Lab Report" | "Medicine Photo" | "Medical History" | "Medical Document"
    """
    raw = f"{extracted_text or ''}"
    low = raw.lower()
    compact = re.sub(r"\s+", "", low)
    fname_low = (filename or "").lower()

    def _hits(patterns: List[str]) -> int:
        score = 0
        for p in patterns:
            if p.startswith("re:"):
                if re.search(p[3:], low):
                    score += 1
            elif p in low or p in compact:
                score += 1
        return score

    rx_low = re.sub(r"(?:not\s+to\s+be\s+sold\s+by\s+retail\s+)?without\s+(?:a\s+)?(?:registered\s+medical\s+practitioner(?:'s)?\s+)?prescription", " ", low)
    rx_compact = re.sub(r"\s+", "", rx_low)

    def _hits_in(patterns: List[str], target_low: str, target_compact: str) -> int:
        score = 0
        for p in patterns:
            if p.startswith("re:"):
                if re.search(p[3:], target_low):
                    score += 1
            elif p in target_low or p in target_compact:
                score += 1
        return score

    rx_score = _hits_in([
        "prescription", "dodprescription", "superscription", "inscription", "signa",
        "re:(\\brx\\b|r/x|\\br\\s*x\\b)",
        "re:\\b(?:tab|tabs|tablet|tablets|cap|caps|capsule|capsules|syp|syrup|inj|injection|oint|ointment|drops)\\b",
        "re:\\b(?:od|bd|bid|tds|tid|qid|qds|prn|sos|hs|1-0-1|1-1-1|1-0-0|0-0-1)\\b",
        "once daily", "twice daily", "thrice daily", "after food", "before food", "at bedtime",
        "dispense", "refill", "sig:", "dosage", "take ", "re:\\b\\d+(?:\\.\\d+)?\\s*(?:mg|mcg)\\b",
    ], rx_low, rx_compact)
    if re.search(r"(?:rx|presc|prescription)", fname_low):
        rx_score += 2
    if re.search(r"(?:m\.?d\.?|mbbs|doctorshospital|lic\.?\s*#|reg\.?\s*no|medicalarts|md\b)", rx_compact):
        rx_score += 1

    lab_score = _hits([
        "lab report", "laboratory", "pathology", "specimen", "reference range", "ref. range",
        "biological ref", "normal range", "observed value", "result", "test name",
        "hemoglobin", "haemoglobin", "re:\\bhb\\b", "hematocrit", "re:\\bhct\\b", "cbc",
        "complete blood count", "hemogram", "ferritin", "folate", "vitamin b12", "vitamin d",
        "hba1c", "fasting glucose", "blood sugar", "lipid", "cholesterol", "ldl", "hdl",
        "triglyceride", "creatinine", "re:\\bbun\\b", "urea", "bilirubin", "sgpt", "sgot",
        "re:\\balt\\b", "re:\\bast\\b", "re:\\btsh\\b", "thyroid", "platelet", "re:\\brbc\\b",
        "re:\\bwbc\\b", "re:\\bmcv\\b", "re:\\bmch\\b", "rdw", "g/dl", "mg/dl", "ng/ml",
        "iu/l", "u/l", "miu/l", "cells/ul", "mmol/l",
    ])
    if re.search(r"(?:lab|cbc|lipid|blood|panel|test|report|thyroid|lft|kft)", fname_low):
        lab_score += 2

    med_pkg_score = _hits([
        "mrp", "batch no", "b.no", "lot no", "lotno", "mfg", "mfgr", "exp date", "expdate",
        "expiry", "use by", "composition", "each film coated tablet", "each capsule contains",
        "keep out of reach", "schedule h", "store in a cool", "not to be sold",
    ])

    history_score = _hits([
        "discharge summary", "clinical note", "consultation note", "medical history",
        "chief complaint", "history of present illness", "physical exam", "physical examination",
        "diagnosis", "impression", "biopsy", "follow-up", "follow up", "assessment",
        "vital signs", "blood pressure", "neck", "findings", "no pain", "cancer",
    ])
    if re.search(r"(?:m\.?d\.?|mbbs|doctorshospital|clinic|hospital|lic\.?\s*#)", compact) and history_score >= 1:
        history_score += 1

    wound_score = _hits([
        "wound", "abrasion", "laceration", "bleeding", "burn", "bruise",
        "scrape", "stitch", "sutures", "ulcer", "blister", "rash", "swelling",
        "injury", "oozing", "granulation", "dressing", "bandage",
    ])
    if re.search(r"(?:wound|injur|cut|burn|rash|bruise|bleed|scrape|abrad|lacerat|stitch|ulcer|scar|swelling)", fname_low):
        wound_score += 2

    # Decide deterministically: Medicine packaging wins over stray "tablet/mg" cues when no Rx/doctor header is present
    has_rx_header = bool(re.search(r"(\brx\b|dodprescription|superscription|signa|\bdr\.?\s+[a-z]|m\.?d\.?|mbbs)", rx_low))
    if med_pkg_score >= 3 and med_pkg_score >= rx_score and not has_rx_header:
        return "Medicine Photo", "Detected medicine packaging details (batch/expiry/composition)"
    if wound_score >= 2 and rx_score < 3 and lab_score < 3 and med_pkg_score < 3:
        return "Wound Progress", "Detected wound or skin injury cues"
    if rx_score >= 3 and rx_score >= lab_score:
        return "Prescription", "Detected prescription/medication instructions"
    if lab_score >= 3 and lab_score > rx_score:
        return "Lab Report", "Detected laboratory parameters or reference ranges"
    if med_pkg_score >= 3 and rx_score < 3:
        return "Medicine Photo", "Detected medicine packaging details (batch/expiry/composition)"
    if history_score >= 3 and lab_score < 3 and rx_score < 3:
        return "Medical History", "Detected clinical examination or consultation note"
    if rx_score >= 2 and med_pkg_score >= 1:
        return "Prescription", "Detected prescription/medication cues"
    if lab_score >= 2:
        return "Lab Report", "Detected lab test cues"
    if med_pkg_score >= 2:
        return "Medicine Photo", "Detected medicine package cues"
    if history_score >= 2:
        return "Medical History", "Detected clinical note cues"
    return "Medical Document", "General health document"

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
}
MAX_FILE_BYTES = 15 * 1024 * 1024


def validate_upload(filename: str, content_type: str, data: bytes) -> Tuple[bool, str]:
    if not filename:
        return False, "Missing filename."
    if len(data) == 0:
        return False, "Uploaded file is empty."
    if len(data) > MAX_FILE_BYTES:
        return False, f"File exceeds maximum allowed size of {MAX_FILE_BYTES // (1024 * 1024)} MB."
    ext = Path(filename).suffix.lower()
    if content_type not in ALLOWED_MIME_TYPES and ext not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
        return False, "Unsupported file format. Upload PDF, PNG, JPG, or WEBP."
    if ext == ".pdf" or content_type == "application/pdf":
        if not data.startswith(b"%PDF"):
            return False, "Invalid PDF signature (%PDF header missing)."
    return True, "ok"


def process_document_bytes(filename: str, content_type: str, data: bytes) -> Dict[str, object]:
    ext = Path(filename).suffix.lower()
    is_pdf = ext == ".pdf" or content_type == "application/pdf"

    if is_pdf:
        text = extract_pdf_with_pypdf(data) or extract_pdf_text_streams(data)
        if text:
            return {
                "status": "processed",
                "ocr_engine": "pdf-stream-parser",
                "extracted_text": text[:4000],
                "summary": f"Extracted {len(text)} characters from digital PDF (verify against original).",
                "missingNote": "Machine-extracted PDF text — verify numeric values and units on original file.",
                "extractedFields": [{"key": "Extracted Characters", "value": str(len(text)), "flag": "Extracted"}],
            }
        return {
            "status": "needs_retry",
            "ocr_engine": "unavailable" if not shutil.which("pdftotext") else "pdftotext",
            "extracted_text": "",
            "summary": "No embedded digital text found (likely a scanned PDF; OCR engine required).",
            "missingNote": "Scanned PDF requires OCR or clinician manual review of the original file.",
            "extractedFields": [],
        }

    # Image validation & local OCR via RapidOCR / PaddleOCR / Ollama Vision (with Tesseract fallback)
    try:
        img = Image.open(io.BytesIO(data))
        width, height = img.size
        img_format = img.format or "IMAGE"
    except Exception as exc:
        return {
            "status": "needs_retry",
            "ocr_engine": "pillow-error",
            "extracted_text": "",
            "summary": f"Image could not be decoded ({exc}).",
            "missingNote": "Re-upload a valid PNG/JPG image.",
            "extractedFields": [],
        }

    # Try unified local OCR engine (RapidOCR + local Ollama Vision fallback)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext or ".png", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)

        from app.services.prescription_scanner.ocr_engine import run_ocr

        ocr_res = run_ocr(str(tmp_path))
        ocr_text = (ocr_res.full_text or "").strip()
        if ocr_text:
            engines = sorted({ln.engine for ln in ocr_res.lines if getattr(ln, "engine", "")})
            engine_label = "+".join(engines) if engines else "local-ocr"
            return {
                "status": "processed",
                "ocr_engine": engine_label,
                "extracted_text": ocr_text[:4000],
                "summary": f"{img_format} ({width}x{height}px) scanned successfully — extracted {len(ocr_res.lines)} line(s) ({len(ocr_text)} chars). Verify details against original.",
                "missingNote": "Machine-extracted text — verify medicine names, numeric values, and units on original image.",
                "extractedFields": [
                    {"key": "Image Format", "value": img_format, "flag": "Stored"},
                    {"key": "Resolution", "value": f"{width}x{height}px", "flag": "Verified Image"},
                    {"key": "Extracted Lines", "value": str(len(ocr_res.lines)), "flag": "Extracted"},
                ],
            }
    except Exception:
        pass
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass

    tesseract_bin = shutil.which("tesseract")
    if tesseract_bin:
        tmp_t = None
        try:
            with tempfile.NamedTemporaryFile(suffix=ext or ".png", delete=False) as tmp:
                tmp.write(data)
                tmp_t = Path(tmp.name)
            proc = subprocess.run(
                [tesseract_bin, str(tmp_t), "stdout"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            ocr_text = proc.stdout.strip()
        finally:
            if tmp_t is not None:
                try:
                    tmp_t.unlink(missing_ok=True)
                except Exception:
                    pass
        return {
            "status": "processed" if ocr_text else "needs_retry",
            "ocr_engine": "tesseract",
            "extracted_text": ocr_text[:4000],
            "summary": f"{img_format} ({width}x{height}px) processed with Tesseract OCR.",
            "missingNote": "Machine OCR output — verify medicine names and numbers against original image.",
            "extractedFields": [
                {"key": "Resolution", "value": f"{width}x{height}px", "flag": "Verified Image"}
            ],
        }

    return {
        "status": "processed",
        "ocr_engine": "image-metadata-only",
        "extracted_text": "",
        "summary": f"Original {img_format} image stored safely ({width}x{height}px). No readable text was detected; ready for visual clinician review.",
        "missingNote": "No text detected on this image — visual verification required.",
        "extractedFields": [
            {"key": "Image Format", "value": img_format, "flag": "Stored"},
            {"key": "Resolution", "value": f"{width}x{height}px", "flag": "Stored"},
        ],
    }
