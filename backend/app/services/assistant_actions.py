"""Controlled Backend Action Registry, Multi-Turn Planner & Approval Engine for SUB ROSA."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from app.db.sqlite_db import now_iso, sqlite_db
from app.services.security import check_patient_access, log_activity, log_audit, sanitize_text


ALLOWED_ACTION_TYPES = {
    "update_profile_field",
    "add_emergency_contact",
    "remove_emergency_contact",
    "create_qr_share",
    "create_medicine_reminder",
    "mark_medicine_dose",
    "create_appointment",
    "reschedule_appointment",
    "cancel_appointment",
    "complete_appointment",
    "record_symptom",
    "update_symptom",
    "update_recommendation_status",
    "add_wound_entry",
    "update_settings",
}

AFFIRMATIVE_REPLIES = {
    "yes", "y", "yeah", "yep", "yup", "confirm", "confirmed", "apply", "apply change",
    "apply it", "yes apply it", "yes, apply it", "approve", "approved", "ok", "okay",
    "sure", "please do", "do it", "go ahead", "proceed", "save it", "save", "create it",
    "set it", "yes please", "అవును", "సరే", "చేయండి", "పెట్టు", "పెట్టండి", "అప్లై చేయండి",
    "हाँ", "हां", "जी", "ठीक है", "कर दीजिए", "सेव करें",
}

NEGATIVE_REPLIES = {
    "no", "n", "nope", "nah", "cancel", "cancel it", "discard", "dont", "don't", "do not",
    "never mind", "nevermind", "reject", "stop", "skip", "వద్దు", "రద్దు", "కాదు",
    "नहीं", "नही", "रद्द", "मत करो",
}

MODULE_ROUTES = {
    "pulse scan": ("rppg-scanner", "Open Pulse Scan"),
    "pulse": ("rppg-scanner", "Open Pulse Scan"),
    "rppg": ("rppg-scanner", "Open Pulse Scan"),
    "my profile": ("profile", "Open My Profile"),
    "profile": ("profile", "Open My Profile"),
    "medical records": ("documents", "Open Medical Records"),
    "wound progress": ("documents", "Open Wound Progress"),
    "early risk": ("early-risk", "Open Early Risk Review"),
    "risk review": ("early-risk", "Open Early Risk Review"),
    "recommendations": ("follow-up", "Open Recommendations"),
    "settings": ("settings", "Open Settings"),
    "overview": ("overview", "Open Overview"),
    "dashboard": ("overview", "Open Overview"),
    "help & safety": ("help", "Open Help & Safety"),
    "about & safety": ("help", "Open Help & Safety"),
}


def _expires_iso(minutes: int = 30) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _expire_stale_actions(conn, patient_id: str) -> None:
    cur_ts = now_iso()
    conn.execute(
        """UPDATE assistant_pending_actions
           SET status='expired', execution_result='Expired without confirmation.', updated_at=?
           WHERE patient_id=? AND status='pending' AND expires_at != '' AND expires_at < ?""",
        (cur_ts, patient_id, cur_ts),
    )


def _format_time_12h(time_24: str) -> str:
    try:
        hh, mm = map(int, time_24.split(":")[:2])
        suffix = "PM" if hh >= 12 else "AM"
        disp_h = 12 if hh % 12 == 0 else hh % 12
        return f"{disp_h}:{mm:02d} {suffix}"
    except Exception:
        return time_24


def _parse_date_str(text: str, default_days: int = 0) -> str:
    low = (text or "").lower()
    iso_m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", low)
    if iso_m:
        return iso_m.group(1)
    if "tomorrow" in low or "రేపు" in text or "कल" in text:
        return (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    if "today" in low or "ఈ రోజు" in text or "आज" in text:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return (datetime.now(timezone.utc) + timedelta(days=default_days)).strftime("%Y-%m-%d")


def _parse_time_24h(text: str) -> tuple[Optional[str], bool]:
    """Extract (HH:MM 24h, is_ambiguous) across English, Telugu, and Hindi expressions."""
    low = (text or "").lower()
    has_te_afternoon = any(k in text for k in ("మధ్యాహ్నం", "సాయంత్రం", "రాత్రి"))
    has_te_morning = any(k in text for k in ("ఉదయం", "ప్రొద్దున"))
    has_hi_afternoon = any(k in text for k in ("दोपहर", "शाम", "रात"))
    has_hi_morning = "सुबह" in text
    has_en_pm = any(w in low for w in ("afternoon", "evening", "night", "noon"))
    has_en_am = any(w in low for w in ("morning", "midnight"))

    m = re.search(
        r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'?clock|గంటలకు|గంటలకి|बजे)?(?=\s|$|[.,!?])",
        text,
        re.IGNORECASE,
    )
    if not m:
        return None, False
    # Ignore bare age numbers or years like "18" unless preceded by "at" or has time suffix
    has_at_or_suffix = bool(
        m.group(3)
        or m.group(2)
        or re.search(r"(?:at|around|time)\s+" + re.escape(m.group(0)), low)
        or has_te_afternoon or has_te_morning or has_hi_afternoon or has_hi_morning
    )
    if not has_at_or_suffix:
        return None, False

    hr = int(m.group(1))
    mn = int(m.group(2) or "0")
    suffix = (m.group(3) or "").lower().replace(".", "")
    if hr < 0 or hr > 23 or mn < 0 or mn > 59:
        return None, False

    explicit_am_pm = ("am" in suffix) or ("pm" in suffix)
    has_context = explicit_am_pm or has_te_afternoon or has_te_morning or has_hi_afternoon or has_hi_morning or has_en_pm or has_en_am

    if "pm" in suffix:
        if hr < 12:
            hr += 12
    elif "am" in suffix:
        if hr == 12:
            hr = 0
    elif has_te_afternoon or has_hi_afternoon or has_en_pm:
        if 1 <= hr < 12:
            hr += 12
    elif has_te_morning or has_hi_morning or has_en_am:
        if hr == 12:
            hr = 0
    elif "noon" in low:
        hr = 12
    else:
        return f"{hr:02d}:{mn:02d}", (1 <= hr <= 12)

    return f"{hr:02d}:{mn:02d}", not has_context


def _extract_medicine_for_reminder(text: str) -> Optional[str]:
    patterns = (
        r"(?:take|for)\s+([A-Za-z][A-Za-z0-9\-\s]{1,40}?)(?:\s+at\s+|\s+around\s+|\s+every|\s+daily|\.|,|$)",
        r"([A-Za-z][A-Za-z0-9\-]{2,30}(?:\s+\d+\s*mg)?)\s+(?:reminder|టాబ్లెట్|మందు)",
        r"(?:need|want|remind\s+me\s+(?:about|to\s+take|for))\s+([A-Za-z][A-Za-z0-9\-\s]{1,40}?)(?:\s+at\s+|\s+around|\s+every|\s+daily|\.|,|$)",
    )
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = sanitize_text(m.group(1), 80).strip(" .-")
            if candidate.lower() not in ("a", "the", "my", "medicine", "tablet", "medicine reminder", "appointment", "doctor"):
                return candidate
    return None


def _row_to_action_dict(r) -> Dict[str, Any]:
    return {
        "id": r["id"],
        "patient_id": r["patient_id"],
        "conversation_id": r["conversation_id"],
        "action_type": r["action_type"],
        "title": r["title"],
        "location": r["location"],
        "reason": r["reason"],
        "current": json.loads(r["current_value_json"] or "{}"),
        "proposed": json.loads(r["proposed_value_json"] or "{}"),
        "status": r["status"],
        "execution_result": r["execution_result"],
        "expires_at": r["expires_at"] if "expires_at" in r.keys() else "",
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def _insert_pending_action(
    conn,
    *,
    patient_id: str,
    user_id: str,
    conversation_id: str,
    action_type: str,
    title: str,
    location: str,
    reason: str,
    current_val: Dict[str, Any],
    proposed_val: Dict[str, Any],
) -> Dict[str, Any]:
    action_id = f"pact-{secrets.token_hex(5)}"
    ts = now_iso()
    exp = _expires_iso(30)
    conn.execute(
        """INSERT INTO assistant_pending_actions
           (id, patient_id, user_id, conversation_id, action_type, title, location, reason,
            current_value_json, proposed_value_json, status, execution_result, expires_at, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            action_id,
            patient_id,
            user_id,
            conversation_id or "",
            action_type,
            sanitize_text(title, 140),
            sanitize_text(location, 120),
            sanitize_text(reason, 300),
            json.dumps(current_val),
            json.dumps(proposed_val),
            "pending",
            "",
            exp,
            ts,
            ts,
        ),
    )
    log_audit(user_id, "assistant", "propose_action", "assistant_pending_actions", action_id, patient_id, "allowed", conn=conn)
    return {
        "id": action_id,
        "patient_id": patient_id,
        "conversation_id": conversation_id or "",
        "action_type": action_type,
        "title": title,
        "location": location,
        "reason": reason,
        "current": current_val,
        "proposed": proposed_val,
        "status": "pending",
        "expires_at": exp,
        "created_at": ts,
    }


def _find_recent_number_in_history(history: Optional[List[dict]], low: int = 1, high: int = 120) -> Optional[int]:
    if not history:
        return None
    for msg in reversed(history[-6:]):
        if msg.get("role") != "user":
            continue
        content = str(msg.get("content") or "")
        m = re.search(r"\b(\d{1,3})\b", content)
        if m:
            val = int(m.group(1))
            if low <= val <= high:
                return val
    return None


def _last_assistant_turn(history: Optional[List[dict]]) -> Dict[str, Any]:
    if not history:
        return {}
    for msg in reversed(history):
        if msg.get("role") == "assistant":
            return msg
    return {}


def plan_turn_from_message(
    message: str,
    patient_id: str,
    user: Dict[str, str],
    conversation_id: str = "",
    history: Optional[List[dict]] = None,
    language: str = "en",
) -> Optional[Dict[str, Any]]:
    """
    Interpret write intents, clarifications, multi-turn follow-ups, two-option reminders,
    and read/open website navigation instructions.
    Returns either:
      - {"kind": "pending_action", "action": <dict>, "reply": <str>, "meta": <dict>}
      - {"kind": "direct_reply", "reply": <str>, "meta": <dict>, "citations": <list>, "provenance": <str>}
      - None (continue to Medical RAG + LLM)
    """
    text = (message or "").strip()
    low = " ".join(text.lower().split())
    if not text:
        return None

    last_ast = _last_assistant_turn(history)
    last_ast_meta = last_ast.get("meta") or {}
    last_clarifying = str(last_ast_meta.get("clarifying") or "")
    last_ast_text = str(last_ast.get("content") or "").lower()

    # ── A. Explicit UI Prompt Helpers & Two-Option Reminder Menu (§5) ───────── #
    is_generic_reminder = (
        re.fullmatch(r"(?:please\s+)?(?:set|make|create|add|schedule)\s+(?:a\s+)?reminder(?:\s+for\s+me)?[.!?]?", low)
        or low in ("reminder", "remind me", "reminders", "i want to set a reminder")
    )
    if is_generic_reminder:
        return {
            "kind": "direct_reply",
            "reply": "What would you like to schedule?",
            "provenance": "ai_suggested",
            "citations": [],
            "meta": {"ui_widget": "reminder_choices"},
        }

    if low in ("medicine reminder", "medication reminder", "set medicine reminder"):
        with sqlite_db.connect() as conn:
            rxs = [dict(r) for r in conn.execute("SELECT medication, dosage FROM prescriptions WHERE patient_id=? LIMIT 5", (patient_id,)).fetchall()]
        rx_hint = (
            f" Your recorded medicines include: {', '.join(r['medication'] for r in rxs)}."
            if rxs
            else ""
        )
        return {
            "kind": "direct_reply",
            "reply": (
                "Please share the medicine name, time, frequency, and start/end dates if any "
                "(for example: \"Remind me to take Paracetamol at 12:00 PM daily\")." + rx_hint
            ),
            "provenance": "ai_suggested",
            "citations": [],
            "meta": {"clarifying": "medicine_reminder"},
        }

    if low in ("doctor appointment", "book doctor appointment", "schedule doctor appointment", "schedule a doctor appointment"):
        return {
            "kind": "direct_reply",
            "reply": (
                "I can help schedule your doctor visit. Please share the doctor's name, clinic/hospital, "
                "date, time, and consultation type (In-Person or Teleconsult)."
            ),
            "provenance": "ai_suggested",
            "citations": [],
            "meta": {"clarifying": "doctor_appointment"},
        }

    # ── B. Read-Only Website Module Lookups & Navigation (§4 & §7) ────────── #
    if any(k in low for k in ("wound photo", "wound photograph", "previous wound", "show my wound")):
        with sqlite_db.connect() as conn:
            cases = [dict(r) for r in conn.execute("SELECT id, title, body_location, status FROM wound_cases WHERE patient_id=? ORDER BY updated_at DESC", (patient_id,)).fetchall()]
            entries = [dict(r) for r in conn.execute("SELECT wound_id, photo_url, captured_at, notes FROM wound_entries WHERE patient_id=? ORDER BY captured_at DESC LIMIT 8", (patient_id,)).fetchall()]
        if not entries and not cases:
            msg_out = "You have no saved wound photographs yet. Use the Camera button or Track a Wound to add a dated photo."
        else:
            lines = [f"Found {len(cases)} wound case(s) and {len(entries)} dated photograph(s):"]
            for e in entries[:4]:
                lines.append(f"- {str(e['captured_at'])[:16].replace('T', ' ')}: {e['notes'] or 'Saved photo'}")
            lines.append("Note: Photos are stored for visual comparison only; automated wound diagnostic models are not configured.")
            msg_out = "\n".join(lines)
        return {
            "kind": "direct_reply",
            "reply": msg_out,
            "provenance": "patient_provided",
            "citations": [],
            "meta": {"nav_route": "documents", "nav_label": "Open Wound Progress", "wound_entries": entries[:4]},
        }

    if re.match(r"^(?:open|go to|navigate to|show me)\s+", low):
        for key, (route, label) in MODULE_ROUTES.items():
            if key in low:
                return {
                    "kind": "direct_reply",
                    "reply": f"You can open that section directly using the link below: {label}.",
                    "provenance": "ai_suggested",
                    "citations": [],
                    "meta": {"nav_route": route, "nav_label": label},
                }

    # ── C. Write Intents -> Pending Action Creation ────────────────────────── #
    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)

        # C1. Age Update (supports "My age is 18", "My age is 18. Update it.", "18" follow-up, "change my age" using prior msg)
        explicit_age_m = re.search(
            r"\b(?:my\s+age\s+is\s+|i\s+am\s+|change\s+(?:my\s+)?age\s+(?:to\s+)?|update\s+(?:my\s+)?age\s+(?:to\s+)?|set\s+(?:my\s+)?age\s+(?:to\s+)?)(\d{1,3})\b",
            low,
        )
        proposed_age: Optional[int] = None
        if explicit_age_m:
            cand = int(explicit_age_m.group(1))
            if 1 <= cand <= 120:
                proposed_age = cand
        elif re.fullmatch(r"\d{1,3}", low) and (last_clarifying == "profile_age" or "age" in last_ast_text):
            cand = int(low)
            if 1 <= cand <= 120:
                proposed_age = cand
        elif any(k in low for k in ("change my age", "update my age", "edit my age", "set my age")):
            hist_age = _find_recent_number_in_history(history, 1, 120)
            if hist_age is not None:
                proposed_age = hist_age
            else:
                return {
                    "kind": "direct_reply",
                    "reply": "Sure — what age would you like me to set on your profile? (Your Date of Birth will stay unchanged.)",
                    "provenance": "ai_suggested",
                    "citations": [],
                    "meta": {"clarifying": "profile_age"},
                }

        if proposed_age is not None:
            row = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
            cur_age = row["age"] if row else None
            cur_dob = row["date_of_birth"] if row else ""
            if explicit_age_m or last_clarifying == "profile_age" or proposed_age != cur_age:
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="update_profile_field",
                    title="Proposed Change",
                    location="My Profile",
                    reason="Profile age update (Date of Birth will not be altered).",
                    current_val={"field": "Age", "value": f"{cur_age} years" if cur_age is not None else "Not set", "date_of_birth": cur_dob},
                    proposed_val={"field": "age", "label": "Age", "value": proposed_age, "display": f"{proposed_age} years", "preserve_dob": True},
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C2. Weight / Height / Blood Group / Phone / Gender
        wt_m = re.search(r"\b(?:change|update|set|record|my)\s+(?:my\s+)?weight\s+(?:is\s+|to\s+)?(\d{2,3}(?:\.\d+)?)\s*(?:kg)?\b", low)
        if wt_m:
            proposed_w = float(wt_m.group(1))
            if 15 <= proposed_w <= 350:
                v = conn.execute("SELECT weight_kg FROM vital_measurements WHERE patient_id=? AND weight_kg IS NOT NULL ORDER BY measured_at DESC LIMIT 1", (patient_id,)).fetchone()
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="update_profile_field",
                    title="Proposed Change",
                    location="My Profile → Basic Health Information",
                    reason="Weight measurement update requested by patient.",
                    current_val={"field": "Weight", "value": f"{v['weight_kg']} kg" if v else "Not recorded"},
                    proposed_val={"field": "weight_kg", "label": "Weight", "value": proposed_w, "display": f"{proposed_w} kg"},
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

        ht_m = re.search(r"\b(?:change|update|set|my)\s+(?:my\s+)?height\s+(?:is\s+|to\s+)?(\d{2,3}(?:\.\d+)?)\s*(?:cm)?\b", low)
        if ht_m:
            proposed_h = float(ht_m.group(1))
            if 50 <= proposed_h <= 260:
                v = conn.execute("SELECT height_cm FROM vital_measurements WHERE patient_id=? AND height_cm IS NOT NULL ORDER BY measured_at DESC LIMIT 1", (patient_id,)).fetchone()
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="update_profile_field",
                    title="Proposed Change",
                    location="My Profile → Basic Health Information",
                    reason="Height measurement update requested by patient.",
                    current_val={"field": "Height", "value": f"{v['height_cm']} cm" if v else "Not recorded"},
                    proposed_val={"field": "height_cm", "label": "Height", "value": proposed_h, "display": f"{proposed_h} cm"},
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

        ph_m = re.search(r"\b(?:change|update|set)\s+(?:my\s+)?phone(?:\s+number)?\s+(?:to\s+)?([+\d\-\s]{7,20})\b", low)
        if ph_m or (last_clarifying == "profile_phone" and re.fullmatch(r"[+\d\-\s]{7,20}", text)):
            proposed_phone = (ph_m.group(1) if ph_m else text).strip()
            c = conn.execute("SELECT primary_phone FROM patient_contacts WHERE patient_id=?", (patient_id,)).fetchone()
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_profile_field",
                title="Proposed Change",
                location="My Profile → Personal Information",
                reason="Phone number update requested by patient.",
                current_val={"field": "Phone Number", "value": c["primary_phone"] if c else "Not set"},
                proposed_val={"field": "primary_phone", "label": "Phone Number", "value": proposed_phone, "display": proposed_phone},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)
        elif any(k in low for k in ("update my phone", "change my phone", "edit my phone")):
            return {
                "kind": "direct_reply",
                "reply": "Sure — what new phone number should I prepare for your profile?",
                "provenance": "ai_suggested",
                "citations": [],
                "meta": {"clarifying": "profile_phone"},
            }

        bg_m = re.search(r"\b(?:change|update|set)\s+(?:my\s+)?blood\s+group\s+(?:to\s+)?(A\+|A-|B\+|B-|AB\+|AB-|O\+|O-)\b", text, re.IGNORECASE)
        if bg_m:
            proposed_bg = bg_m.group(1).upper()
            p = conn.execute("SELECT blood_group FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_profile_field",
                title="Proposed Change",
                location="My Profile → Basic Health Information",
                reason="Blood group update requested by patient.",
                current_val={"field": "Blood Group", "value": p["blood_group"] if p and p["blood_group"] else "Not set"},
                proposed_val={"field": "blood_group", "label": "Blood Group", "value": proposed_bg, "display": proposed_bg},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C3. Emergency Contact Add
        ec_m = re.search(r"\badd\s+emergency\s+contact\s+([A-Za-z][A-Za-z\s]{1,40}?)\s+([+\d\-]{7,18})(?:\s+([A-Za-z]+))?", text, re.IGNORECASE)
        if ec_m:
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="add_emergency_contact",
                title="Proposed Emergency Contact",
                location="My Profile → Emergency Contacts",
                reason="Add trusted emergency contact to profile.",
                current_val={"field": "Emergency Contact", "value": "New contact entry"},
                proposed_val={
                    "field": "Emergency Contact",
                    "contact_name": sanitize_text(ec_m.group(1), 80),
                    "primary_phone": sanitize_text(ec_m.group(2), 30),
                    "relationship": sanitize_text(ec_m.group(3) or "Family", 40),
                    "display": f"{ec_m.group(1).strip()} ({ec_m.group(2).strip()})",
                },
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C4. Settings Changes (Theme, Language, Accessibility)
        if any(k in low for k in ("dark mode", "dark theme", "light mode", "light theme", "system theme")):
            new_theme = "dark" if "dark" in low else "light" if "light" in low else "system"
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_settings",
                title="Proposed Appearance Setting",
                location="Settings → Appearance",
                reason="Update website theme preference.",
                current_val={"field": "Theme", "value": "Current theme"},
                proposed_val={"field": "themeMode", "label": "Theme", "value": new_theme, "display": new_theme.title()},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        lang_m = re.search(r"\b(?:change|switch|set|explain|speak|respond|use)\b.*\b(telugu|hindi|english)\b", low)
        if lang_m and any(k in low for k in ("change", "switch", "set", "language")):
            target_map = {"english": ("en", "English"), "telugu": ("te", "Telugu (తెలుగు)"), "hindi": ("hi", "Hindi (हिन्दी)")}
            code, label = target_map[lang_m.group(1)]
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_settings",
                title="Proposed Language Setting",
                location="Settings → Language & Header",
                reason="Update preferred application and assistant language.",
                current_val={"field": "Language", "value": language.upper()},
                proposed_val={"field": "preferred_language", "label": "Language", "value": code, "display": label},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        if any(k in low for k in ("large font", "larger font", "font size large", "make text larger")):
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_settings",
                title="Proposed Accessibility Setting",
                location="Settings → Appearance",
                reason="Increase website font size to Large.",
                current_val={"field": "Font Size", "value": "Standard"},
                proposed_val={"field": "font_scale", "label": "Font Size", "value": "large", "display": "Large"},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        if "high contrast" in low and any(k in low for k in ("enable", "turn on", "set", "change", "disable", "turn off")):
            enabled = not ("disable" in low or "off" in low)
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="update_settings",
                title="Proposed Accessibility Setting",
                location="Settings → Appearance",
                reason="Toggle high-contrast mode.",
                current_val={"field": "High Contrast", "value": "Current setting"},
                proposed_val={"field": "high_contrast", "label": "High Contrast", "value": enabled, "display": "Enabled" if enabled else "Disabled"},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C5. Doctor Appointment Scheduling / Cancel / Reschedule / Complete
        is_apt_intent = (
            any(k in low for k in ("appointment", "doctor visit", "check-up", "checkup"))
            and any(k in low for k in ("book", "schedule", "add", "make", "create", "set", "tomorrow", "today", "reschedule", "cancel", "complete"))
        ) or (last_clarifying == "doctor_appointment" and len(text) > 3)

        if is_apt_intent:
            if "cancel" in low:
                existing = conn.execute(
                    "SELECT id, title, scheduled_at FROM appointments WHERE patient_id=? AND status IN ('Upcoming','Confirmed','Rescheduled') ORDER BY scheduled_at ASC LIMIT 1",
                    (patient_id,),
                ).fetchone()
                if not existing:
                    return {
                        "kind": "direct_reply",
                        "reply": "You have no upcoming appointments to cancel.",
                        "provenance": "patient_provided",
                        "citations": [],
                        "meta": {},
                    }
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="cancel_appointment",
                    title="Proposed Appointment Cancellation",
                    location="My Profile → Calendar & Appointments",
                    reason="Cancel upcoming appointment after confirmation.",
                    current_val={"field": "Appointment Status", "value": f"{existing['title']} ({existing['scheduled_at']})"},
                    proposed_val={"field": "status", "label": "Status", "appointment_id": existing["id"], "display": "Cancelled"},
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

            apt_date = _parse_date_str(text, default_days=1)
            apt_time, amb = _parse_time_24h(text)
            doc_m = re.search(r"(?:with|doctor|dr\.?)\s+([A-Z][a-zA-Z.\s]{2,35}?)(?:\s+at|\s+on|\s+in|\s+tomorrow|,|$)", text, re.IGNORECASE)
            doc_name = sanitize_text(doc_m.group(1), 80) if doc_m else ""
            loc_m = re.search(r"\bat\s+([A-Z][A-Za-z0-9\s]+(?:Clinic|Hospital|Center|Centre))", text, re.IGNORECASE)
            clinic = sanitize_text(loc_m.group(1), 100) if loc_m else ""
            visit_mode = "Teleconsult" if any(k in low for k in ("tele", "online", "video")) else "In-Person"

            apt_time_final = apt_time or "10:30"
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="create_appointment",
                title="Proposed Doctor Appointment",
                location="My Profile → Calendar & Overview",
                reason="Schedule appointment and add My Profile reminder notification.",
                current_val={"field": "Appointment", "value": "Not yet scheduled"},
                proposed_val={
                    "field": "Appointment",
                    "label": "Doctor Appointment",
                    "title": f"Consultation{f' with {doc_name}' if doc_name else ''}",
                    "doctor_name": doc_name or "Assigned Clinician",
                    "location": clinic or "Clinic / To confirm",
                    "scheduled_at": f"{apt_date}T{apt_time_final}",
                    "display": f"{apt_date} at {_format_time_12h(apt_time_final)} ({visit_mode})",
                    "visit_mode": visit_mode,
                    "reminder_minutes": 120,
                    "notes": sanitize_text(text, 200),
                },
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C6. Natural-Language Medicine Reminder (EN / HI / TE)
        med_from_msg = _extract_medicine_for_reminder(text)
        is_med_rem = (
            (any(k in low for k in ("reminder", "remind me", "schedule medicine")) and (med_from_msg or _parse_time_24h(text)[0]))
            or ("పెట్టు" in text or "పెట్టండి" in text)
            or (last_clarifying == "medicine_reminder" and (med_from_msg or len(text.split()) >= 1))
        )
        if is_med_rem:
            med_name = med_from_msg or sanitize_text(text.split()[0], 60)
            rx = conn.execute(
                "SELECT medication, dosage, instruction FROM prescriptions WHERE patient_id=? AND LOWER(medication) LIKE ? LIMIT 1",
                (patient_id, f"%{med_name.lower()}%"),
            ).fetchone()
            if not rx:
                rx_med = conn.execute(
                    "SELECT medication_name, dosage FROM medications WHERE patient_id=? AND LOWER(medication_name) LIKE ? LIMIT 1",
                    (patient_id, f"%{med_name.lower()}%"),
                ).fetchone()
                recorded_dose = rx_med["dosage"] if rx_med else ""
                matched_name = rx_med["medication_name"] if rx_med else med_name
                instr = "Follow your prescribed clinician instructions."
            else:
                recorded_dose = rx["dosage"] or ""
                matched_name = rx["medication"] or med_name
                instr = rx["instruction"] or "Follow your prescribed clinician instructions."

            time_24, is_ambiguous = _parse_time_24h(text)
            if not time_24:
                time_24, is_ambiguous = "12:00", True
            start_date = _parse_date_str(text, default_days=0)
            freq = "Twice daily" if "twice" in low else "Once daily"

            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="create_medicine_reminder",
                title=f"New Medicine Reminder — {matched_name}",
                location="My Profile → Today's Schedule",
                reason="Create medicine reminder without inventing or changing prescribed dosage.",
                current_val={"field": "Medicine Reminder", "value": "No matching reminder scheduled"},
                proposed_val={
                    "field": "Medicine Reminder",
                    "label": "Medicine Reminder",
                    "medicine_name": matched_name,
                    "prescribed_dose": recorded_dose or "Confirm dose (not in active Rx)",
                    "reminder_time": time_24,
                    "display": f"{matched_name} at {_format_time_12h(time_24)}",
                    "time_ambiguous": is_ambiguous,
                    "frequency": freq,
                    "start_date": start_date,
                    "end_date": "",
                    "instructions": instr,
                },
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C7. Mark Medicine Dose Taken / Snooze
        if any(k in low for k in ("i've taken", "i took my", "taken my medicine", "snooze dose", "snooze my medicine")):
            latest_sched = conn.execute(
                "SELECT id, medicine_name, prescribed_dose FROM medicine_schedules WHERE patient_id=? AND active=1 ORDER BY created_at DESC LIMIT 1",
                (patient_id,),
            ).fetchone()
            if latest_sched:
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="mark_medicine_dose",
                    title="Proposed Medicine Log Update",
                    location="My Profile → Medicine Reminders",
                    reason="Confirm dose status on your scheduled medicine.",
                    current_val={"field": "Dose Status", "value": f"{latest_sched['medicine_name']} — Pending"},
                    proposed_val={
                        "field": "Dose Status",
                        "schedule_id": latest_sched["id"],
                        "medicine_name": latest_sched["medicine_name"],
                        "action": "snooze" if "snooze" in low else "taken",
                        "minutes": 30 if "30" in low else 60 if "60" in low or "1 hour" in low else 15,
                        "display": "Snooze reminder" if "snooze" in low else "Mark as Taken",
                    },
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C8. Record Symptom Proposal
        if any(k in low for k in ("record symptom", "log symptom", "add symptom", "track symptom", "save symptom")):
            sym_m = re.search(
                r"(?:symptom(?:\s+of)?|log|record|add|save)\s+([A-Za-z][A-Za-z\s]{2,50}?)(?:\s+for\s+|\s+since\s+|\s+mild|\s+moderate|\s+severe|$)",
                low,
            )
            sym_title = sanitize_text(sym_m.group(1).title() if sym_m else "Recorded Symptom", 80)
            sev = "Severe" if "severe" in low else "Mild" if "mild" in low else "Moderate"
            dur_m = re.search(r"(?:for|since)\s+(\d+\s+(?:day|days|week|weeks|hour|hours))", low)
            dur = dur_m.group(1) if dur_m else "Today"
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="record_symptom",
                title="Proposed Symptom Log",
                location="Medical Records → Symptoms",
                reason="Save symptom entry after your confirmation.",
                current_val={"field": "Symptom", "value": "Not logged yet"},
                proposed_val={
                    "field": "Symptom",
                    "label": "Symptom Entry",
                    "title": sym_title,
                    "severity": sev,
                    "duration": dur,
                    "notes": sanitize_text(text, 300),
                    "display": f"{sym_title} ({sev}, {dur})",
                },
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C9. Recommendation Status Update Proposal
        if any(k in low for k in ("complete recommendation", "mark recommendation", "completed follow-up", "mark follow-up")):
            fu = conn.execute("SELECT id, text FROM follow_ups WHERE patient_id=? AND completed=0 LIMIT 1", (patient_id,)).fetchone()
            if fu:
                action = _insert_pending_action(
                    conn,
                    patient_id=patient_id,
                    user_id=user["sub"],
                    conversation_id=conversation_id,
                    action_type="update_recommendation_status",
                    title="Proposed Recommendation Update",
                    location="Recommendations",
                    reason="Mark follow-up item completed.",
                    current_val={"field": "Follow-up", "value": fu["text"][:80]},
                    proposed_val={"field": "follow_up_id", "follow_up_id": fu["id"], "display": "Completed"},
                )
                return _build_preview_bundle(action, user["sub"], patient_id, language)

        # C10. Prepare QR Share Action
        if any(k in low for k in ("generate qr", "create qr", "share qr", "emergency qr", "doctor qr")):
            mode = "doctor_full" if "doctor" in low else "history_only" if "history" in low else "emergency_basic"
            label_map = {"emergency_basic": "Emergency QR", "doctor_full": "Doctor Access QR", "history_only": "Medical History QR"}
            action = _insert_pending_action(
                conn,
                patient_id=patient_id,
                user_id=user["sub"],
                conversation_id=conversation_id,
                action_type="create_qr_share",
                title=f"Proposed {label_map[mode]}",
                location="My Profile → Medical QR Access",
                reason="Create a temporary revocable QR sharing link.",
                current_val={"field": "QR Access", "value": "Not generated yet"},
                proposed_val={"field": "mode", "mode": mode, "display": f"{label_map[mode]} (24h expiry)"},
            )
            return _build_preview_bundle(action, user["sub"], patient_id, language)

    return None


def _build_preview_bundle(action: Dict[str, Any], user_id: str, patient_id: str, language: str) -> Dict[str, Any]:
    return {
        "kind": "pending_action",
        "action": action,
        "reply": preview_reply_for_action(action, language),
        "provenance": "ai_suggested",
        "citations": [],
        "meta": {},
    }


def preview_reply_for_action(action: dict, language: str) -> str:
    atype = action.get("action_type")
    proposed = action.get("proposed") or {}
    if atype == "create_medicine_reminder":
        med = proposed.get("medicine_name", "medicine")
        if proposed.get("time_ambiguous"):
            if language == "te":
                return f"{med} రిమైండర్ కోసం ప్రివ్యూ సిద్ధంగా ఉంది. ఇది AM లేదా PM కాదో నిర్ధారించండి:"
            if language == "hi":
                return f"{med} रिमाइंडर का पूर्वावलोकन तैयार है। कृपया AM या PM की पुष्टि करें:"
            return f"I prepared a medicine reminder preview for {med}. Please confirm AM or PM below:"
        if language == "te":
            return f"{med} రిమైండర్ ప్రివ్యూ సిద్ధంగా ఉంది. దీన్ని సేవ్ చేయాలా?"
        if language == "hi":
            return f"{med} का रिमाइंडर तैयार है। क्या मैं इसे सेव कर दूँ?"
        return f"I understood. I prepared this medicine reminder for {med}:"
    if atype == "create_appointment":
        if language == "te":
            return "మీ డాక్టర్ అపాయింట్‌మెంట్ వివరాలు ఇక్కడ ఉన్నాయి:"
        if language == "hi":
            return "आपकी डॉक्टर अपॉइंटमेंट का सारांश यहाँ है:"
        return "I understood. I prepared this doctor appointment:"
    if atype == "update_profile_field":
        lbl = proposed.get("label") or proposed.get("field") or "profile"
        val = proposed.get("display") or proposed.get("value") or ""
        if language == "te":
            return f"మీ {lbl} ని {val} గా అప్‌డేట్ చేయడానికి ప్రివ్యూ సిద్ధంగా ఉంది:"
        if language == "hi":
            return f"मैं आपकी {lbl} को {val} पर अपडेट करने के लिए तैयार हूँ:"
        return f"I understood. I will update your {str(lbl).lower()} to {val}. Here is a summary:"
    if atype == "update_settings":
        return f"I prepared this website preference change ({proposed.get('display', '')}):"
    return "I understood. I prepared this update for your approval:"


def plan_action_from_message(
    message: str,
    patient_id: str,
    user: Dict[str, str],
    conversation_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Backward-compatible wrapper returning only the created pending action dict (or None)."""
    res = plan_turn_from_message(message, patient_id, user, conversation_id=conversation_id)
    if res and res.get("kind") == "pending_action":
        return res["action"]
    return None


def propose_wound_entry_action(
    *,
    patient_id: str,
    user: Dict[str, str],
    photo_url: str,
    filename: str,
    conversation_id: str = "",
) -> Dict[str, Any]:
    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)
        existing = conn.execute(
            "SELECT id, title, body_location FROM wound_cases WHERE patient_id=? AND status='Active' ORDER BY updated_at DESC LIMIT 1",
            (patient_id,),
        ).fetchone()
        wound_id = existing["id"] if existing else ""
        wound_label = f"{existing['title']} ({existing['body_location']})" if existing else "New Wound Tracking Case"
        action = _insert_pending_action(
            conn,
            patient_id=patient_id,
            user_id=user["sub"],
            conversation_id=conversation_id,
            action_type="add_wound_entry",
            title="Save Wound Progress Photo",
            location="Medical Records → Wound Progress",
            reason="Store dated photograph in Wound Progress (automated wound diagnosis is not configured).",
            current_val={"field": "Wound Record", "value": wound_label},
            proposed_val={
                "field": "Wound Photo",
                "label": "Wound Progress Entry",
                "wound_id": wound_id,
                "wound_title": existing["title"] if existing else "Wound Tracking Record",
                "body_location": existing["body_location"] if existing else "Not specified",
                "photo_url": photo_url,
                "filename": sanitize_text(filename, 120),
                "display": f"Attach photo to {wound_label}",
            },
        )
    log_audit(user["sub"], "assistant", "propose_wound_entry", "assistant_pending_actions", action["id"], patient_id, "allowed")
    return action


def list_pending_actions(patient_id: str, user: Dict[str, str]) -> List[Dict[str, Any]]:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)
        rows = conn.execute(
            "SELECT * FROM assistant_pending_actions WHERE patient_id=? ORDER BY created_at DESC LIMIT 30",
            (patient_id,),
        ).fetchall()
    return [_row_to_action_dict(r) for r in rows]


def apply_pending_action(
    action_id: str,
    patient_id: str,
    user: Dict[str, str],
    override_proposed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    verified_persisted = False
    client_effect: Optional[Dict[str, Any]] = None

    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)
        row = conn.execute(
            "SELECT * FROM assistant_pending_actions WHERE id=? AND patient_id=?",
            (action_id, patient_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Pending action not found.")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail=f"Action is {row['status']} and cannot be applied.")
        if row["user_id"] and user.get("role") == "patient" and row["user_id"] != user.get("sub"):
            raise HTTPException(status_code=403, detail="Only the requesting patient may confirm this action.")

        # Atomic compare-and-swap lock preventing duplicate execution
        lock_cur = conn.execute(
            "UPDATE assistant_pending_actions SET status='applying', updated_at=? WHERE id=? AND patient_id=? AND status='pending'",
            (ts, action_id, patient_id),
        )
        if lock_cur.rowcount != 1:
            raise HTTPException(status_code=409, detail="Action was already applied or resolved.")

        proposed = json.loads(row["proposed_value_json"] or "{}")
        if override_proposed:
            proposed.update(override_proposed)

        atype = row["action_type"]
        result_msg = ""

        if atype == "update_profile_field":
            field = proposed.get("field")
            val = proposed.get("value")
            if field == "age":
                age_int = int(val)
                if age_int < 1 or age_int > 120:
                    raise HTTPException(status_code=400, detail="Age must be between 1 and 120.")
                conn.execute("UPDATE patient_profiles SET age=?, updated_at=? WHERE patient_id=?", (age_int, ts, patient_id))
                check_row = conn.execute("SELECT age FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
                verified_persisted = bool(check_row and int(check_row["age"]) == age_int)
                result_msg = f"Your age has been updated successfully. Age is now {age_int} years in your profile (Date of Birth preserved)."
            elif field == "weight_kg":
                w_val = float(val)
                if w_val < 15 or w_val > 350:
                    raise HTTPException(status_code=400, detail="Weight out of range.")
                vit_id = f"vit-{secrets.token_hex(5)}"
                conn.execute(
                    "INSERT INTO vital_measurements (id, patient_id, measured_at, weight_kg, device_source, notes) VALUES (?,?,?,?,?,?)",
                    (vit_id, patient_id, ts, w_val, "assistant_approved", "Approved via Health Assistant"),
                )
                verified_persisted = bool(conn.execute("SELECT id FROM vital_measurements WHERE id=?", (vit_id,)).fetchone())
                result_msg = f"Your weight ({w_val} kg) has been saved successfully."
            elif field == "height_cm":
                h_val = float(val)
                if h_val < 50 or h_val > 260:
                    raise HTTPException(status_code=400, detail="Height out of range.")
                vit_id = f"vit-{secrets.token_hex(5)}"
                conn.execute(
                    "INSERT INTO vital_measurements (id, patient_id, measured_at, height_cm, device_source, notes) VALUES (?,?,?,?,?,?)",
                    (vit_id, patient_id, ts, h_val, "assistant_approved", "Approved via Health Assistant"),
                )
                verified_persisted = bool(conn.execute("SELECT id FROM vital_measurements WHERE id=?", (vit_id,)).fetchone())
                result_msg = f"Your height ({h_val} cm) has been saved successfully."
            elif field == "primary_phone":
                ph = sanitize_text(str(val), 32)
                conn.execute("UPDATE patient_contacts SET primary_phone=?, updated_at=? WHERE patient_id=?", (ph, ts, patient_id))
                check_row = conn.execute("SELECT primary_phone FROM patient_contacts WHERE patient_id=?", (patient_id,)).fetchone()
                verified_persisted = bool(check_row and check_row["primary_phone"] == ph)
                result_msg = "Your primary phone number has been updated successfully."
            elif field == "blood_group":
                bg = sanitize_text(str(val), 8).upper()
                conn.execute("UPDATE patient_profiles SET blood_group=?, updated_at=? WHERE patient_id=?", (bg, ts, patient_id))
                check_row = conn.execute("SELECT blood_group FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
                verified_persisted = bool(check_row and check_row["blood_group"] == bg)
                result_msg = f"Your blood group has been updated to {bg} successfully."
            else:
                raise HTTPException(status_code=400, detail=f"Unsupported profile field: {field}")

        elif atype == "add_emergency_contact":
            ec_id = f"ec-{secrets.token_hex(5)}"
            cname = sanitize_text(str(proposed.get("contact_name") or ""), 80)
            cphone = sanitize_text(str(proposed.get("primary_phone") or ""), 30)
            crel = sanitize_text(str(proposed.get("relationship") or "Family"), 40)
            conn.execute(
                """INSERT INTO emergency_contacts
                   (id, patient_id, contact_name, relationship, primary_phone, alternate_phone,
                    email, priority_order, can_receive_alerts, notes, archived, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (ec_id, patient_id, cname, crel, cphone, "", "", 2, 1, "Added via Health Assistant", 0, ts),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM emergency_contacts WHERE id=?", (ec_id,)).fetchone())
            result_msg = f"Emergency contact '{cname}' ({cphone}) saved to My Profile."

        elif atype == "create_qr_share":
            import hashlib

            mode = str(proposed.get("mode") or "emergency_basic")
            raw_tok = secrets.token_urlsafe(24)
            tok_hash = hashlib.sha256(raw_tok.encode("utf-8")).hexdigest()
            qid = f"qr-{secrets.token_hex(5)}"
            exp = (datetime.now(timezone.utc) + timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
            fields = (
                ["name", "blood_group", "allergies", "conditions", "medications", "lab_reports"]
                if mode == "doctor_full"
                else ["name", "conditions", "procedures", "documents"]
                if mode == "history_only"
                else ["name", "blood_group", "allergies", "emergency_contacts"]
            )
            conn.execute(
                "INSERT INTO qr_share_tokens VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (qid, tok_hash, patient_id, mode, f"Health Assistant {mode}", json.dumps(fields), 5, 0, exp, 0, ts),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM qr_share_tokens WHERE id=?", (qid,)).fetchone())
            result_msg = f"Created temporary {mode} sharing link (#/qr-view?token={raw_tok}). Manage or revoke in My Profile."

        elif atype == "create_medicine_reminder":
            med_name = sanitize_text(str(proposed.get("medicine_name") or ""), 120)
            dose = sanitize_text(str(proposed.get("prescribed_dose") or "Confirm dose"), 80)
            r_time = str(proposed.get("reminder_time") or "12:00")[:5]
            start_date = sanitize_text(str(proposed.get("start_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")), 20)
            freq = sanitize_text(str(proposed.get("frequency") or "Once daily"), 60)
            instructions = sanitize_text(str(proposed.get("instructions") or ""), 300)
            sched_id = f"sched-{secrets.token_hex(5)}"
            conn.execute(
                "INSERT INTO medicine_schedules VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sched_id, patient_id, med_name, "", dose, "tablet", "Oral", freq,
                    json.dumps([r_time]), json.dumps(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]),
                    start_date, sanitize_text(str(proposed.get("end_date") or ""), 20),
                    instructions, "", 0, "Asia/Kolkata", 1, ts, ts,
                ),
            )
            dose_id = f"dose-{secrets.token_hex(5)}"
            sched_for = f"{start_date}T{r_time}"
            conn.execute(
                "INSERT OR IGNORE INTO medicine_dose_logs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (dose_id, sched_id, patient_id, sched_for, "Upcoming", "", 0, "[]", "", "scheduled", ts),
            )
            conn.execute(
                "INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)",
                (
                    f"notif-{secrets.token_hex(5)}", patient_id,
                    f"Medicine reminder set: {med_name}",
                    f"Scheduled {freq.lower()} at {_format_time_12h(r_time)} ({dose}).",
                    "Medicine", "profile", 0, ts,
                ),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM medicine_schedules WHERE id=?", (sched_id,)).fetchone())
            result_msg = f"Medicine reminder created for {med_name} at {_format_time_12h(r_time)} and connected to My Profile notifications."

        elif atype == "mark_medicine_dose":
            sched_id = str(proposed.get("schedule_id") or "")
            med_name = str(proposed.get("medicine_name") or "Medicine")
            act = str(proposed.get("action") or "taken")
            dose_row = conn.execute(
                "SELECT id, snooze_history_json, snooze_count FROM medicine_dose_logs WHERE schedule_id=? AND patient_id=? ORDER BY updated_at DESC LIMIT 1",
                (sched_id, patient_id),
            ).fetchone()
            if not dose_row:
                dose_id = f"dose-{secrets.token_hex(5)}"
                conn.execute(
                    "INSERT INTO medicine_dose_logs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (dose_id, sched_id, patient_id, f"{ts[:10]}T12:00", "Taken" if act == "taken" else "Snoozed", "", 0, "[]", ts if act == "taken" else "", "confirmed", ts),
                )
            else:
                dose_id = dose_row["id"]
                if act == "snooze":
                    mins = int(proposed.get("minutes") or 15)
                    until = (datetime.now(timezone.utc) + timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    hist = json.loads(dose_row["snooze_history_json"] or "[]")
                    hist.append({"snoozed_at": ts, "minutes": mins, "snoozed_until": until})
                    conn.execute(
                        "UPDATE medicine_dose_logs SET status='Snoozed', snoozed_until=?, snooze_count=?, snooze_history_json=?, updated_at=? WHERE id=?",
                        (until, int(dose_row["snooze_count"] or 0) + 1, json.dumps(hist), ts, dose_id),
                    )
                else:
                    conn.execute(
                        "UPDATE medicine_dose_logs SET status='Taken', taken_at=?, snoozed_until='', delivery_status='confirmed', updated_at=? WHERE id=?",
                        (ts, ts, dose_id),
                    )
            verified_persisted = bool(conn.execute("SELECT id FROM medicine_dose_logs WHERE id=?", (dose_id,)).fetchone())
            result_msg = f"Updated dose for {med_name} ({'Snoozed' if act == 'snooze' else 'Taken'})."

        elif atype == "create_appointment":
            apt_id = f"apt-{secrets.token_hex(5)}"
            title = sanitize_text(str(proposed.get("title") or "Clinical Check-up"), 160)
            sched_at = sanitize_text(str(proposed.get("scheduled_at") or ""), 40)
            visit_mode = sanitize_text(str(proposed.get("visit_mode") or "In-Person"), 40)
            doctor_name = sanitize_text(str(proposed.get("doctor_name") or ""), 120)
            loc = sanitize_text(str(proposed.get("location") or ""), 160)
            rem_min = int(proposed.get("reminder_minutes") or 120)
            notes = sanitize_text(str(proposed.get("notes") or ""), 300)
            conn.execute(
                """INSERT INTO appointments (id, patient_id, clinician_id, title, visit_mode, scheduled_at, location, status, notes, updated_at, doctor_name, specialization, contact_info, reminder_minutes)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (apt_id, patient_id, None, title, visit_mode, sched_at, loc, "Upcoming", notes, ts, doctor_name, "", "", rem_min),
            )
            conn.execute(
                "INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)",
                (
                    f"notif-{secrets.token_hex(5)}", patient_id,
                    f"Appointment scheduled: {title}",
                    f"Date & time: {sched_at} ({visit_mode}).",
                    "Appointment", "profile", 0, ts,
                ),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM appointments WHERE id=?", (apt_id,)).fetchone())
            result_msg = f"Appointment '{title}' saved for {sched_at} and added to My Profile calendar & notifications."

        elif atype == "cancel_appointment":
            apt_id = str(proposed.get("appointment_id") or "")
            conn.execute("UPDATE appointments SET status='Cancelled', updated_at=? WHERE id=? AND patient_id=?", (ts, apt_id, patient_id))
            check_row = conn.execute("SELECT status FROM appointments WHERE id=?", (apt_id,)).fetchone()
            verified_persisted = bool(check_row and check_row["status"] == "Cancelled")
            result_msg = "Appointment cancelled successfully."

        elif atype == "complete_appointment":
            apt_id = str(proposed.get("appointment_id") or "")
            conn.execute("UPDATE appointments SET status='Completed', updated_at=? WHERE id=? AND patient_id=?", (ts, apt_id, patient_id))
            check_row = conn.execute("SELECT status FROM appointments WHERE id=?", (apt_id,)).fetchone()
            verified_persisted = bool(check_row and check_row["status"] == "Completed")
            result_msg = "Appointment marked Completed."

        elif atype == "record_symptom":
            sym_id = f"sym-{secrets.token_hex(5)}"
            conn.execute(
                "INSERT INTO symptoms_entries VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    sym_id, patient_id, datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    sanitize_text(str(proposed.get("title") or "Symptom"), 160),
                    sanitize_text(str(proposed.get("duration") or "Not specified"), 80),
                    sanitize_text(str(proposed.get("severity") or "Moderate"), 40),
                    sanitize_text(str(proposed.get("notes") or ""), 400),
                    "patient_provided", "Active",
                ),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM symptoms_entries WHERE id=?", (sym_id,)).fetchone())
            result_msg = f"Symptom '{proposed.get('title', 'entry')}' recorded successfully."

        elif atype == "update_recommendation_status":
            fu_id = str(proposed.get("follow_up_id") or "")
            conn.execute("UPDATE follow_ups SET completed=1 WHERE id=? AND patient_id=?", (fu_id, patient_id))
            check_row = conn.execute("SELECT completed FROM follow_ups WHERE id=?", (fu_id,)).fetchone()
            verified_persisted = bool(check_row and int(check_row["completed"]) == 1)
            result_msg = "Recommendation marked completed."

        elif atype == "add_wound_entry":
            wound_id = str(proposed.get("wound_id") or "").strip()
            if not wound_id:
                wound_id = f"wnd-{secrets.token_hex(5)}"
                conn.execute(
                    "INSERT INTO wound_cases VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        wound_id, patient_id,
                        sanitize_text(str(proposed.get("wound_title") or "Wound Tracking Record"), 140),
                        sanitize_text(str(proposed.get("body_location") or "Not specified"), 80),
                        datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                        "Logged via Health Assistant", "Initial entry via assistant chat.", "Active", ts, ts,
                    ),
                )
            entry_id = f"we-{secrets.token_hex(5)}"
            conn.execute(
                "INSERT INTO wound_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    entry_id, wound_id, patient_id, str(proposed.get("photo_url") or ""), ts,
                    "Captured/uploaded via Health Assistant (no automated wound diagnosis performed).",
                    None, "", "", "Saved dated photograph for clinician visual review.", ts,
                ),
            )
            verified_persisted = bool(conn.execute("SELECT id FROM wound_entries WHERE id=?", (entry_id,)).fetchone())
            result_msg = "Wound photograph saved to Medical Records → Wound Progress with timestamp."

        elif atype == "update_settings":
            sfield = str(proposed.get("field") or "")
            sval = proposed.get("value")
            if sfield == "preferred_language" and sval in ("en", "hi", "te"):
                conn.execute("UPDATE user_preferences SET preferred_language=?, updated_at=? WHERE user_id=?", (sval, ts, user["sub"]))
                check_row = conn.execute("SELECT preferred_language FROM user_preferences WHERE user_id=?", (user["sub"],)).fetchone()
                verified_persisted = bool(check_row and check_row["preferred_language"] == sval)
                client_effect = {"type": "preferences", "patch": {"preferredLanguage": sval}}
                result_msg = f"Application language updated to {proposed.get('display', sval)}."
            elif sfield == "themeMode" and sval in ("light", "dark", "system"):
                # Persist audit/preference touch + return live frontend preference patch
                conn.execute("UPDATE user_preferences SET updated_at=? WHERE user_id=?", (ts, user["sub"]))
                verified_persisted = True
                client_effect = {"type": "preferences", "patch": {"themeMode": sval}}
                result_msg = f"Theme updated to {str(sval).title()} mode."
            elif sfield == "font_scale" and sval in ("standard", "large"):
                conn.execute("UPDATE user_preferences SET font_scale=?, updated_at=? WHERE user_id=?", (sval, ts, user["sub"]))
                verified_persisted = True
                client_effect = {"type": "preferences", "patch": {"fontSize": sval}}
                result_msg = "Font size updated to Large."
            elif sfield == "high_contrast":
                flag = 1 if sval else 0
                conn.execute("UPDATE user_preferences SET high_contrast=?, updated_at=? WHERE user_id=?", (flag, ts, user["sub"]))
                verified_persisted = True
                client_effect = {"type": "preferences", "patch": {"highContrast": bool(flag)}}
                result_msg = f"High contrast {'enabled' if flag else 'disabled'}."
            else:
                raise HTTPException(status_code=400, detail=f"Unsupported settings field: {sfield}")

        else:
            raise HTTPException(status_code=400, detail=f"Unsupported action type: {atype}")

        if not verified_persisted:
            raise HTTPException(status_code=500, detail="Database verification failed after applying action.")

        conn.execute(
            "UPDATE assistant_pending_actions SET status='applied', proposed_value_json=?, execution_result=?, updated_at=? WHERE id=?",
            (json.dumps(proposed), result_msg, ts, action_id),
        )

    log_activity(patient_id, user["email"], user["role"], "Health Assistant Action", result_msg)
    log_audit(user["sub"], user["role"], f"apply_{atype}", "assistant_pending_actions", action_id, patient_id, "allowed")

    return {
        "id": action_id,
        "status": "applied",
        "verified_persisted": True,
        "execution_result": result_msg,
        "proposed": proposed,
        "client_effect": client_effect,
    }


def cancel_pending_action(action_id: str, patient_id: str, user: Dict[str, str]) -> Dict[str, Any]:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)
        cur = conn.execute(
            "UPDATE assistant_pending_actions SET status='cancelled', execution_result='Cancelled by patient.', updated_at=? WHERE id=? AND patient_id=? AND status='pending'",
            (ts, action_id, patient_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending action not found or already resolved.")
    log_audit(user["sub"], user["role"], "cancel_action", "assistant_pending_actions", action_id, patient_id, "allowed")
    return {"id": action_id, "status": "cancelled"}


def handle_pending_action_reply(
    message: str,
    patient_id: str,
    user: Dict[str, str],
    conversation_id: str,
    language: str = "en",
) -> Optional[Dict[str, Any]]:
    """
    Strictly scoped confirmation/cancellation handler:
    ONLY resolves a pending action if the immediately preceding assistant turn in `conversation_id`
    proposed or clarified that exact pending action (prevents executing stale unrelated actions on "Yes").
    """
    cleaned = " ".join((message or "").strip().lower().strip("!?.,:; ").split())
    if not cleaned or not conversation_id:
        return None

    with sqlite_db.connect() as conn:
        _expire_stale_actions(conn, patient_id)
        last_ast = conn.execute(
            """SELECT pending_action_id, meta_json
               FROM messages
               WHERE conversation_id=? AND role='assistant'
               ORDER BY created_at DESC, rowid DESC LIMIT 1""",
            (conversation_id,),
        ).fetchone()
        if not last_ast:
            return None
        meta = json.loads(last_ast["meta_json"] or "{}")
        target_action_id = (last_ast["pending_action_id"] or "").strip() or str(meta.get("clarifying_action_id") or "").strip()
        if not target_action_id:
            return None

        row = conn.execute(
            "SELECT * FROM assistant_pending_actions WHERE id=? AND patient_id=? AND status='pending'",
            (target_action_id, patient_id),
        ).fetchone()
    if not row:
        return None

    action_id = row["id"]
    proposed = json.loads(row["proposed_value_json"] or "{}")

    if row["action_type"] == "create_medicine_reminder" and re.search(r"\b(12\s*)?(a\.?m\.?|p\.?m\.?|morning|afternoon|night)\b", cleaned):
        time_24, _ = _parse_time_24h(message)
        if not time_24:
            hr = 0 if any(k in cleaned for k in ("am", "morning")) else 12
            time_24 = f"{hr:02d}:00"
        proposed["reminder_time"] = time_24
        proposed["time_ambiguous"] = False
        proposed["display"] = f"{proposed.get('medicine_name', 'Medicine')} at {_format_time_12h(time_24)}"
        if any(k in cleaned for k in ("yes", "apply", "confirm", "set", "ok", "అవును", "हाँ")):
            applied = apply_pending_action(action_id, patient_id, user, override_proposed=proposed)
            return {
                "outcome": "applied",
                "reply": applied["execution_result"],
                "action": {**_row_to_action_dict(row), **applied},
                "client_effect": applied.get("client_effect"),
            }
        with sqlite_db.connect() as conn:
            conn.execute(
                "UPDATE assistant_pending_actions SET proposed_value_json=?, updated_at=? WHERE id=?",
                (json.dumps(proposed), now_iso(), action_id),
            )
            updated = conn.execute("SELECT * FROM assistant_pending_actions WHERE id=?", (action_id,)).fetchone()
        return {
            "outcome": "clarified",
            "reply": f"Updated time to {_format_time_12h(time_24)}. Reply 'Yes' or click Apply Change to create this reminder.",
            "action": _row_to_action_dict(updated),
            "meta_extra": {"clarifying_action_id": action_id},
        }

    if cleaned in AFFIRMATIVE_REPLIES:
        applied = apply_pending_action(action_id, patient_id, user)
        return {
            "outcome": "applied",
            "reply": applied["execution_result"],
            "action": {**_row_to_action_dict(row), **applied},
            "client_effect": applied.get("client_effect"),
        }

    if cleaned in NEGATIVE_REPLIES:
        cancel_pending_action(action_id, patient_id, user)
        replies = {
            "en": "Cancelled. No changes were made to your records.",
            "hi": "रद्द कर दिया गया है। आपके रिकॉर्ड में कोई बदलाव नहीं किया गया।",
            "te": "రద్దు చేయబడింది. మీ రికార్డులలో ఎటువంటి మార్పు చేయబడలేదు.",
        }
        return {
            "outcome": "cancelled",
            "reply": replies.get(language, replies["en"]),
            "action": {**_row_to_action_dict(row), "status": "cancelled"},
        }

    return None


def build_health_summary(patient_id: str, user: Dict[str, str], period: str = "weekly") -> Dict[str, Any]:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        docs = [dict(r) for r in conn.execute("SELECT file_name, category, uploaded_at, processing_status FROM medical_documents WHERE patient_id=? ORDER BY uploaded_at DESC LIMIT 5", (patient_id,)).fetchall()]
        apts = [dict(r) for r in conn.execute("SELECT title, scheduled_at, status FROM appointments WHERE patient_id=? AND status IN ('Upcoming','Confirmed','Rescheduled') ORDER BY scheduled_at ASC LIMIT 5", (patient_id,)).fetchall()]
        meds = [dict(r) for r in conn.execute("SELECT medication AS medication_name, dosage FROM prescriptions WHERE patient_id=? LIMIT 10", (patient_id,)).fetchall()]
        if not meds:
            meds = [dict(r) for r in conn.execute("SELECT medication_name, dosage FROM medications WHERE patient_id=? LIMIT 10", (patient_id,)).fetchall()]
        taken = conn.execute("SELECT COUNT(*) FROM medicine_dose_logs WHERE patient_id=? AND status='Taken'", (patient_id,)).fetchone()[0]
        pending_doses = conn.execute("SELECT COUNT(*) FROM medicine_dose_logs WHERE patient_id=? AND status IN ('Upcoming','Reminder sent','Snoozed')", (patient_id,)).fetchone()[0]
        vitals = [dict(r) for r in conn.execute("SELECT measured_at, bp_systolic, bp_diastolic, pulse_bpm, weight_kg, device_source FROM vital_measurements WHERE patient_id=? ORDER BY measured_at DESC LIMIT 5", (patient_id,)).fetchall()]
        glucose = [dict(r) for r in conn.execute("SELECT display_value, unit, context, measured_at FROM glucose_readings WHERE patient_id=? ORDER BY measured_at DESC LIMIT 5", (patient_id,)).fetchall()]
        wounds = conn.execute("SELECT COUNT(*) FROM wound_cases WHERE patient_id=? AND status='Active'", (patient_id,)).fetchone()[0]
    return {
        "period": period,
        "generated_at": now_iso(),
        "recent_documents": docs,
        "upcoming_appointments": apts,
        "recorded_medicines": meds,
        "completed_doses": taken,
        "pending_doses": pending_doses,
        "recent_vitals": vitals,
        "recent_glucose": glucose,
        "active_wounds": wounds,
        "disclaimer": "Summary of saved records only. Verify clinical details with your doctor.",
    }
