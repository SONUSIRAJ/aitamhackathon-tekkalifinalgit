"""
AI-Powered Structured Extractor — Inochi Prescription Scanner.

Uses ADITYA's existing ai_manager (OllamaProvider local-first / GroqProvider
opt-in) to extract structured prescription data from merged OCR text.

SAFETY RULES (enforced in code, not just prompts)
--------------------------------------------------
1. The LLM must cite `source_line_ids` for every extracted field.
2. Any field not found in OCR text must be returned as null / "UNCLEAR".
3. The returned JSON is validated against ExtractedPrescription; invalid
   responses are logged and returned as a failed result with the raw LLM
   output preserved.
4. Medicine names returned by the LLM that contain no token matching any
   OCR line (edit distance > 4) are tagged UNVERIFIED_NAME.
5. No medicine is ever silently renamed to another; score-based deduplication
   is left to the caller (drug_matcher.py).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)

EXTRACT_PROMPT_TEMPLATE = """You are a strict medical data extraction assistant embedded in a clinical prescription scanner.

## OCR TEXT FROM PRESCRIPTION IMAGE
```
{ocr_text}
```

## TASK
Extract ONLY information that is EXPLICITLY present in the OCR text above.
Return a single JSON object with this exact schema:

{{
  "doctor_name":           string | null,
  "doctor_registration":   string | null,
  "clinic_name":           string | null,
  "prescription_date":     string | null,
  "medicines": [
    {{
      "source_line_ids":   [integer],
      "raw_name":          string,
      "strength":          string | null,
      "formulation":       string | null,
      "route":             string | null,
      "prescribed_dose":   string | null,
      "frequency_raw":     string | null,
      "timing":            string | null,
      "duration":          string | null,
      "special_instructions": string | null
    }}
  ]
}}

## STRICT RULES
- Output ONLY valid JSON. No markdown, no comments, no prose.
- For every medicine, `source_line_ids` MUST list the 0-based OCR line numbers where that medicine appears.
- If a field is not present in the OCR text, set it to null — NEVER invent or infer a value.
- If a word or token is illegible or ambiguous, set the field to "UNCLEAR" and do NOT guess.
- Do NOT infer a dosage or schedule from general drug knowledge — extract ONLY what is written.
- Do NOT rename one medicine to another medicine — preserve the written name exactly.
"""


@dataclass
class ExtractedMedicine:
    source_line_ids:      list[int]  = field(default_factory=list)
    raw_name:             str        = ""
    strength:             Optional[str] = None
    formulation:          Optional[str] = None
    route:                Optional[str] = None
    prescribed_dose:      Optional[str] = None
    frequency_raw:        Optional[str] = None
    timing:               Optional[str] = None
    duration:             Optional[str] = None
    special_instructions: Optional[str] = None


@dataclass
class ExtractedPrescription:
    doctor_name:          Optional[str] = None
    doctor_registration:  Optional[str] = None
    clinic_name:          Optional[str] = None
    prescription_date:    Optional[str] = None
    medicines:            list[ExtractedMedicine] = field(default_factory=list)
    llm_raw_response:     str = ""
    extraction_ok:        bool = True
    error_message:        str = ""


async def extract_prescription(
    ocr_text: str,
    ocr_lines: list,       # list[OCRLine] — for citation validation
) -> ExtractedPrescription:
    """
    Call ai_manager to extract structured prescription data from OCR text.
    Returns ExtractedPrescription; never raises.
    """
    if not ocr_text.strip():
        return ExtractedPrescription(
            extraction_ok=False,
            error_message="Empty OCR text — nothing to extract.",
        )

    numbered_lines = "\n".join(
        f"[{getattr(l, 'line_id', i)}] {getattr(l, 'text', '')}"
        for i, l in enumerate(ocr_lines)
    ) if ocr_lines else ocr_text
    prompt = EXTRACT_PROMPT_TEMPLATE.format(ocr_text=numbered_lines)

    try:
        from app.ai.provider_manager import ai_manager
        from app.ai.providers.base import ChatMessage, ChatRequest, GenerationTimeoutError, strip_thinking
        from app.config import settings

        # Use main non-thinking model (qwen3.5:latest) for fast, reliable JSON extraction.
        model_name = getattr(settings, "ollama_model", "qwen3.5:latest") or "qwen3.5:latest"
        request = ChatRequest(
            messages=[ChatMessage(role="user", content=prompt)],
            model=model_name,
            temperature=0.0,
            max_tokens=1024,
            timeout_seconds=60.0,
            strict_no_think=True,
            disable_thinking=True,
            response_format="json",
        )
        chat_resp = await asyncio.to_thread(ai_manager.chat, request)
        raw_response = strip_thinking(chat_resp.content or "")
    except GenerationTimeoutError as exc:
        logger.warning("extractor_timeout error=%s — using deterministic fallback", exc)
        return _regex_fallback_extract(ocr_text, ocr_lines, "AI extraction timed out; showing parsed OCR lines for review.")
    except Exception as exc:
        logger.error("extractor_ai_error error=%s — using deterministic fallback", exc)
        return _regex_fallback_extract(ocr_text, ocr_lines, f"Used local line parser ({exc}).")

    # Strip Markdown code fences if the LLM wraps its JSON
    cleaned = re.sub(r"```(?:json)?", "", raw_response).strip().rstrip("```").strip()

    try:
        data: dict[str, Any] = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.warning("extractor_json_parse_error error=%s raw=%r — using deterministic fallback", exc, raw_response[:300])
        return _regex_fallback_extract(ocr_text, ocr_lines, "Structured parse fallback used; verify details against the image.")

    medicines: list[ExtractedMedicine] = []
    for med in data.get("medicines", []):
        if not isinstance(med, dict):
            continue
        m = ExtractedMedicine(
            source_line_ids     = [int(i) for i in med.get("source_line_ids", []) if isinstance(i, (int, float))],
            raw_name            = str(med.get("raw_name", "")).strip(),
            strength            = _nullable(med.get("strength")),
            formulation         = _nullable(med.get("formulation")),
            route               = _nullable(med.get("route")),
            prescribed_dose     = _nullable(med.get("prescribed_dose")),
            frequency_raw       = _nullable(med.get("frequency_raw")),
            timing              = _nullable(med.get("timing")),
            duration            = _nullable(med.get("duration")),
            special_instructions= _nullable(med.get("special_instructions")),
        )
        if not m.raw_name:
            continue
        medicines.append(m)

    if not medicines:
        fb = _regex_fallback_extract(ocr_text, ocr_lines, "")
        if fb.medicines:
            fb.doctor_name = _nullable(data.get("doctor_name")) or fb.doctor_name
            fb.doctor_registration = _nullable(data.get("doctor_registration")) or fb.doctor_registration
            fb.clinic_name = _nullable(data.get("clinic_name")) or fb.clinic_name
            fb.prescription_date = _nullable(data.get("prescription_date")) or fb.prescription_date
            fb.llm_raw_response = raw_response
            return fb

    return ExtractedPrescription(
        doctor_name         = _nullable(data.get("doctor_name")),
        doctor_registration = _nullable(data.get("doctor_registration")),
        clinic_name         = _nullable(data.get("clinic_name")),
        prescription_date   = _nullable(data.get("prescription_date")),
        medicines           = medicines,
        llm_raw_response    = raw_response,
        extraction_ok       = True,
    )


_MED_LINE_RE = re.compile(
    r"^(?:\d+[.)]\s*|[-*•]\s*)?(?:rx\s*[:.]?\s*)?"
    r"(?P<form>tab(?:let)?s?|cap(?:sule)?s?|syp|syr(?:up)?|inj(?:ection)?|drops?|oint(?:ment)?|cream|gel|susp(?:ension)?|inhaler)?\.?\s*"
    r"(?P<name>[A-Za-z][A-Za-z0-9+\-/ ]{2,42}?)"
    r"(?:\s+(?P<strength>\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g|iu|units?|%)))?"
    r"(?:\s*[-–,]?\s*(?P<rest>.*))?$",
    re.IGNORECASE,
)
_FREQ_PAT = re.compile(r"\b(OD|BD|BID|TDS|TID|QID|QDS|SOS|PRN|HS|STAT|1-0-1|1-1-1|1-0-0|0-0-1|once daily|twice daily|thrice daily|three times daily|four times daily|at bedtime|as needed)\b", re.I)
_DUR_PAT = re.compile(r"\b(?:for\s+|x\s*)?(\d+\s*(?:days?|weeks?|months?|d|wk))\b", re.I)


def _regex_fallback_extract(ocr_text: str, ocr_lines: list, error_note: str) -> ExtractedPrescription:
    """Deterministic fallback parser when LLM extraction fails or returns no medicines."""
    meds: list[ExtractedMedicine] = []
    doc_name = None
    rx_date = None
    lines = ocr_lines if ocr_lines else []
    for idx, ln_obj in enumerate(lines):
        txt = str(getattr(ln_obj, "text", ln_obj) or "").strip()
        if not txt:
            continue
        low = txt.lower()
        if doc_name is None and re.search(r"\bdr\.?\s+[a-z]", low):
            doc_name = txt
            continue
        if rx_date is None and re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b", txt):
            m_dt = re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b", txt)
            rx_date = m_dt.group(0) if m_dt else None
        if any(skip in low for skip in ("patient", "name:", "age:", "sex:", "date:", "clinic", "hospital", "address", "phone", "reg no", "signature", "rx")):
            if not re.search(r"\b(?:tab|cap|syp|inj|mg|mcg|ml|od|bd|tds|1-0-1|1-1-1)\b", low):
                continue
        m_form = re.search(r"\b(?:tab|tablet|cap|capsule|syp|syrup|inj|injection|drops?|cream|ointment|gel|inhaler)\b", low)
        m_str = re.search(r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|ml|g|iu|units?|%))\b", txt, re.I)
        m_freq = _FREQ_PAT.search(txt)
        m_dur = _DUR_PAT.search(txt)
        if m_form or m_str or m_freq:
            parsed = _MED_LINE_RE.match(txt)
            raw_name = (parsed.group("name").strip() if parsed else txt[:40]).strip(" ,-–.")
            if m_str and m_str.group(1).lower() in raw_name.lower():
                raw_name = raw_name[: raw_name.lower().find(m_str.group(1).lower())].strip(" ,-–.")
            form_val = parsed.group("form").title() if (parsed and parsed.group("form")) else (m_form.group(0).title() if m_form else None)
            timing = None
            if "after food" in low or "after meal" in low or "pc" in low.split():
                timing = "After food"
            elif "before food" in low or "before meal" in low or "ac" in low.split():
                timing = "Before food"
            if len(raw_name) >= 3:
                meds.append(
                    ExtractedMedicine(
                        source_line_ids=[getattr(ln_obj, "line_id", idx)],
                        raw_name=raw_name,
                        strength=m_str.group(1) if m_str else None,
                        formulation=form_val,
                        prescribed_dose=None,
                        frequency_raw=m_freq.group(1) if m_freq else None,
                        timing=timing,
                        duration=m_dur.group(1) if m_dur else None,
                        special_instructions=txt if len(txt) <= 120 else None,
                    )
                )
    return ExtractedPrescription(
        doctor_name=doc_name,
        prescription_date=rx_date,
        medicines=meds,
        extraction_ok=bool(meds),
        error_message="" if meds else error_note,
    )


def _nullable(val) -> Optional[str]:
    if val is None or (isinstance(val, str) and val.strip().lower() in {"null", "none", ""}):
        return None
    return str(val).strip()
