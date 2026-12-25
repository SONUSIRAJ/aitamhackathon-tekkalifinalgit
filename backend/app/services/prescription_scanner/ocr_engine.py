"""
OCR Engine — Inochi Prescription Scanner.

Uses PaddleOCR (PP-OCRv5, Apache-2.0) for local text detection and recognition.

Each extracted line exposes:
  • text          — recognized text
  • confidence    — per-line OCR confidence (0.0-1.0)
  • bbox          — 4-point polygon [[x,y], ...]
  • engine        — 'paddle'

PaddleOCR is imported lazily so the server starts even if paddleocr is not installed;
a clear warning is logged in that case and an empty result is returned gracefully.

SAFETY: Entirely local — no data is sent to any cloud API.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

LOW_CONF_THRESHOLD = 0.65   # lines below this will be re-tried by htr_engine

_OCR_CACHE: dict[str, tuple[float, "OCRResult"]] = {}
_CACHE_TTL  = 3600
_CACHE_MAX  = 100

_paddle_instance = None
_rapid_instance = None


def _get_paddle():
    global _paddle_instance
    if _paddle_instance is None:
        try:
            from paddleocr import PaddleOCR
            _paddle_instance = PaddleOCR(use_textline_orientation=True, lang="en")
            logger.info("paddleocr_loaded")
        except Exception:
            _paddle_instance = None
    return _paddle_instance


def _get_rapidocr():
    global _rapid_instance
    if _rapid_instance is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _rapid_instance = RapidOCR()
            logger.info("rapidocr_loaded")
        except Exception as exc:
            logger.info("rapidocr_unavailable reason=%s", exc)
            _rapid_instance = None
    return _rapid_instance


@dataclass
class OCRLine:
    text: str
    confidence: float
    bbox: list = field(default_factory=list)   # [[x,y], [x,y], [x,y], [x,y]]
    engine: str = "paddle"
    line_id: int = 0


@dataclass
class OCRResult:
    lines: list[OCRLine] = field(default_factory=list)
    full_text: str = ""
    avg_confidence: float = 0.0
    low_conf_indices: list[int] = field(default_factory=list)


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _cached(key: str) -> OCRResult | None:
    entry = _OCR_CACHE.get(key)
    if entry and (time.time() - entry[0]) < _CACHE_TTL:
        return entry[1]
    _OCR_CACHE.pop(key, None)
    return None


def _store(key: str, result: OCRResult) -> None:
    if len(_OCR_CACHE) >= _CACHE_MAX:
        oldest = min(_OCR_CACHE, key=lambda k: _OCR_CACHE[k][0])
        _OCR_CACHE.pop(oldest, None)
    _OCR_CACHE[key] = (time.time(), result)


def run_ocr(image_path: str) -> OCRResult:
    """
    Run local OCR using the best available engine:
      1. Digital PDF text extraction (pypdf) for `.pdf` prescriptions
      2. PaddleOCR (if installed)
      3. RapidOCR ONNX PP-OCRv4 (fast, local, 4-point bounding boxes)
      4. Local Ollama Vision OCR (`qwen3.5:latest`) fallback when text is missing or sparse
    """
    cache_key = _sha256(image_path)
    cached = _cached(cache_key)
    if cached and cached.lines:
        logger.debug("ocr_cache_hit path=%s", image_path)
        return cached

    result = _run_best_ocr(image_path)
    if result.lines:
        _store(cache_key, result)
    logger.info(
        "ocr_done path=%s lines=%d avg_conf=%.2f low_conf=%d",
        image_path,
        len(result.lines),
        result.avg_confidence,
        len(result.low_conf_indices),
    )
    return result


def _run_best_ocr(image_path: str) -> OCRResult:
    from pathlib import Path

    if Path(image_path).suffix.lower() == ".pdf":
        pdf_res = _run_pdf_text(image_path)
        if pdf_res.lines:
            return pdf_res
        return OCRResult()

    # 1. PaddleOCR if installed
    paddle_res = _run_paddle(image_path)
    if paddle_res.lines and len(paddle_res.full_text.strip()) >= 10:
        return paddle_res

    # 2. RapidOCR ONNX (PP-OCRv4 with real bounding boxes)
    rapid_res = _run_rapidocr(image_path)
    # Use RapidOCR directly when readable text has decent confidence.
    # For cursive/handwritten prescriptions (low avg_conf or noisy text), also try local Ollama Vision OCR.
    if rapid_res.lines and len(rapid_res.full_text.strip()) >= 10:
        if rapid_res.avg_confidence >= 0.78:
            return rapid_res
        vision_res = _run_ollama_vision_ocr(image_path)
        if vision_res.lines and len(vision_res.full_text.strip()) >= 15:
            # Keep RapidOCR bounding boxes if available, otherwise return cleaner Vision transcription
            return vision_res
        return rapid_res

    # 3. Local Ollama Vision OCR (`qwen3.5:latest`) for handwriting or when classical OCR yields too little text
    vision_res = _run_ollama_vision_ocr(image_path)
    if vision_res.lines:
        return vision_res

    return rapid_res if rapid_res.lines else paddle_res


def _run_pdf_text(pdf_path: str) -> OCRResult:
    try:
        from pypdf import PdfReader

        reader = PdfReader(pdf_path)
        raw_lines: list[str] = []
        for page in reader.pages:
            txt = page.extract_text() or ""
            for ln in txt.splitlines():
                clean = ln.strip()
                if clean:
                    raw_lines.append(clean)
        lines = [
            OCRLine(text=ln, confidence=0.90, bbox=[], engine="pypdf", line_id=i)
            for i, ln in enumerate(raw_lines)
        ]
        return OCRResult(
            lines=lines,
            full_text="\n".join(l.text for l in lines),
            avg_confidence=0.90 if lines else 0.0,
            low_conf_indices=[],
        )
    except Exception as exc:
        logger.warning("pdf_ocr_error path=%s error=%s", pdf_path, exc)
        return OCRResult()


def _run_rapidocr(image_path: str) -> OCRResult:
    ocr = _get_rapidocr()
    if ocr is None:
        return OCRResult()
    try:
        raw, _ = ocr(image_path)
    except Exception as exc:
        logger.warning("rapidocr_error path=%s error=%s", image_path, exc)
        return OCRResult()
    if not raw:
        return OCRResult()

    lines: list[OCRLine] = []
    low_conf: list[int] = []
    for idx, entry in enumerate(raw):
        if not entry or len(entry) < 3:
            continue
        poly, text, score = entry[0], str(entry[1] or "").strip(), float(entry[2] or 0.0)
        if not text:
            continue
        bbox = [[int(round(p[0])), int(round(p[1]))] for p in poly] if poly is not None and len(poly) >= 4 else []
        lines.append(OCRLine(text=text, confidence=score, bbox=bbox, engine="rapidocr", line_id=idx))
        if score < LOW_CONF_THRESHOLD:
            low_conf.append(idx)

    avg_conf = (sum(l.confidence for l in lines) / len(lines)) if lines else 0.0
    return OCRResult(
        lines=lines,
        full_text="\n".join(l.text for l in lines),
        avg_confidence=avg_conf,
        low_conf_indices=low_conf,
    )


def _run_ollama_vision_ocr(image_path: str) -> OCRResult:
    """Transcribe text locally using Ollama Vision (`qwen3.5:latest`) when classical OCR is missing or sparse."""
    try:
        import base64
        import io
        from PIL import Image, ImageOps
        from app.ai.provider_manager import ai_manager
        from app.ai.providers.base import ChatMessage, ChatRequest, strip_thinking
        from app.config import settings

        with Image.open(image_path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            if max(im.width, im.height) > 1600:
                im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=88)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        vision_model = getattr(settings, "ollama_vision_model", "") or settings.ollama_model
        req = ChatRequest(
            messages=[
                ChatMessage(
                    role="user",
                    content=(
                        "Transcribe ALL readable text on this prescription image line by line exactly as written. "
                        "Preserve medicine names, strengths (mg/ml), dosages, frequencies (OD/BD/TDS/1-0-1), "
                        "durations, doctor name, and date. Output ONLY the transcribed lines with no commentary."
                    ),
                    images=[b64],
                )
            ],
            model=vision_model,
            temperature=0.0,
            max_tokens=1024,
            timeout_seconds=60.0,
            strict_no_think=True,
        )
        resp = ai_manager.chat(req)
        raw_txt = strip_thinking(resp.content or "").strip()
        if not raw_txt:
            return OCRResult()
        raw_lines = [ln.strip() for ln in raw_txt.splitlines() if ln.strip() and not ln.strip().startswith("```")]
        lines = [
            OCRLine(text=ln, confidence=0.72, bbox=[], engine="vision_ocr", line_id=i)
            for i, ln in enumerate(raw_lines)
        ]
        return OCRResult(
            lines=lines,
            full_text="\n".join(l.text for l in lines),
            avg_confidence=0.72 if lines else 0.0,
            low_conf_indices=[],
        )
    except Exception as exc:
        logger.warning("vision_ocr_unavailable path=%s err=%s", image_path, exc)
        return OCRResult()


def _run_paddle(image_path: str) -> OCRResult:
    ocr = _get_paddle()
    if ocr is None:
        logger.warning("paddleocr_not_available — returning empty OCRResult")
        return OCRResult()

    try:
        raw = ocr.predict(image_path)
    except Exception as exc:
        logger.error("paddleocr_error path=%s error=%s", image_path, exc)
        return OCRResult()

    if not raw or not raw[0]:
        return OCRResult()

    # PaddleOCR 3.x structure: list of dicts/OCRResult objects
    record = raw[0]
    dt_polys   = record.get("dt_polys", []) or []
    rec_texts  = record.get("rec_texts", record.get("rec_text", [])) or []
    rec_scores = record.get("rec_scores", record.get("rec_score", [])) or []

    lines: list[OCRLine] = []
    low_conf: list[int]  = []

    for idx, (poly, text, score) in enumerate(zip(dt_polys, rec_texts, rec_scores)):
        # Normalise polygon to list[list[int]] (poly may be a numpy.ndarray)
        bbox = [[int(p[0]), int(p[1])] for p in poly] if (poly is not None and len(poly) > 0) else []
        line = OCRLine(
            text=text.strip(),
            confidence=float(score),
            bbox=bbox,
            engine="paddle",
            line_id=idx,
        )
        lines.append(line)
        if float(score) < LOW_CONF_THRESHOLD:
            low_conf.append(idx)

    full_text = "\n".join(l.text for l in lines)
    avg_conf  = (sum(l.confidence for l in lines) / len(lines)) if lines else 0.0

    return OCRResult(
        lines=lines,
        full_text=full_text,
        avg_confidence=avg_conf,
        low_conf_indices=low_conf,
    )
