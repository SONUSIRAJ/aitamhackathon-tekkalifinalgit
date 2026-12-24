"""Smart Patient Care API Router: Glucose, Appointments, Medicine Reminders, Emergency SOS, and Secure QR Access."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import qrcode
import qrcode.image.svg

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.db.sqlite_db import now_iso, sqlite_db
from app.services.security import (
    check_patient_access,
    get_current_user,
    get_media_user,
    log_audit,
    sanitize_text,
    verify_session_token,
)

DEFAULT_PATIENT_ID = "PT-SR-0042"
PHOTO_DIR = Path(__file__).resolve().parents[2] / "runtime_data" / "profile_photos"
PHOTO_DIR.mkdir(parents=True, exist_ok=True)

router = APIRouter(prefix="/api/smart", tags=["smart-care"])

VALID_GLUCOSE_CONTEXTS = {
    "fasting",
    "before_breakfast",
    "after_breakfast",
    "before_lunch",
    "after_lunch",
    "before_dinner",
    "after_dinner",
    "bedtime",
    "other",
}

VALID_APPT_STATUSES = {"Upcoming", "Confirmed", "Rescheduled", "Completed", "Cancelled"}
VALID_EMERGENCY_QR_FIELDS = {
    "name",
    "initials",
    "patient_id_masked",
    "dob",
    "blood_group",
    "allergies",
    "conditions",
    "emergency_contacts",
    "medical_alerts",
}


def _optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[Dict[str, str]]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        return None
    return verify_session_token(token)


def _hash_qr_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 1. DAILY BLOOD GLUCOSE
# ---------------------------------------------------------------------------


class GlucoseIn(BaseModel):
    value: float = Field(..., gt=1.0, lt=1500.0)
    unit: str = Field(default="mg/dL")
    context: str = Field(default="other")
    measured_at: str = Field(default="")
    source: str = Field(default="manual_entry")
    notes: str = Field(default="", max_length=300)


class GlucoseTargetIn(BaseModel):
    fasting_min_mg_dl: Optional[float] = Field(default=None, ge=40, le=200)
    fasting_max_mg_dl: Optional[float] = Field(default=None, ge=70, le=300)
    post_meal_max_mg_dl: Optional[float] = Field(default=None, ge=90, le=400)
    configured_by: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=300)


@router.get("/glucose")
def list_glucose_readings(
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM glucose_readings WHERE patient_id=? ORDER BY measured_at DESC LIMIT 100",
                (patient_id,),
            ).fetchall()
        ]
        target_row = conn.execute(
            "SELECT * FROM glucose_targets WHERE patient_id=?",
            (patient_id,),
        ).fetchone()
    return {
        "readings": rows,
        "target": dict(target_row) if target_row else None,
    }


@router.post("/glucose")
def add_glucose_reading(
    payload: GlucoseIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    unit = payload.unit if payload.unit in ("mg/dL", "mmol/L") else "mg/dL"
    ctx = payload.context if payload.context in VALID_GLUCOSE_CONTEXTS else "other"
    value_mg_dl = round(payload.value * 18.0182, 1) if unit == "mmol/L" else round(payload.value, 1)
    if value_mg_dl < 15 or value_mg_dl > 1200:
        raise HTTPException(status_code=400, detail="Glucose value is outside plausible physiological range.")
    measured_at = sanitize_text(payload.measured_at, 40) or now_iso()
    source = payload.source if payload.source in ("manual_entry", "lab_report", "glucometer") else "manual_entry"
    rec_id = f"glu-{secrets.token_hex(5)}"
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO glucose_readings VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                rec_id,
                patient_id,
                value_mg_dl,
                round(payload.value, 2),
                unit,
                ctx,
                measured_at,
                source,
                sanitize_text(payload.notes, 300),
                now_iso(),
            ),
        )
        conn.execute(
            "INSERT INTO activity_events VALUES (?,?,?,?,?,?,?,?)",
            (
                f"act-{secrets.token_hex(5)}",
                patient_id,
                user["email"],
                user["role"],
                "Blood Glucose",
                f"Recorded {round(payload.value, 1)} {unit} ({ctx.replace('_', ' ')}).",
                "patient_provided",
                now_iso(),
            ),
        )
    log_audit(user["sub"], user["role"], "add_glucose", "glucose_readings", rec_id, patient_id, "allowed")
    return list_glucose_readings(patient_id=patient_id, user=user)


@router.put("/glucose/target")
def set_glucose_target(
    payload: GlucoseTargetIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO glucose_targets (patient_id, fasting_min_mg_dl, fasting_max_mg_dl, post_meal_max_mg_dl, configured_by, notes, updated_at)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(patient_id) DO UPDATE SET
                 fasting_min_mg_dl=excluded.fasting_min_mg_dl,
                 fasting_max_mg_dl=excluded.fasting_max_mg_dl,
                 post_meal_max_mg_dl=excluded.post_meal_max_mg_dl,
                 configured_by=excluded.configured_by,
                 notes=excluded.notes,
                 updated_at=excluded.updated_at""",
            (
                patient_id,
                payload.fasting_min_mg_dl,
                payload.fasting_max_mg_dl,
                payload.post_meal_max_mg_dl,
                sanitize_text(payload.configured_by, 120) or user["email"],
                sanitize_text(payload.notes, 300),
                now_iso(),
            ),
        )
    return list_glucose_readings(patient_id=patient_id, user=user)


@router.delete("/glucose/{reading_id}")
def delete_glucose_reading(
    reading_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    with sqlite_db.connect() as conn:
        conn.execute("DELETE FROM glucose_readings WHERE id=? AND patient_id=?", (reading_id, patient_id))
    return list_glucose_readings(patient_id=patient_id, user=user)


# ---------------------------------------------------------------------------
# 2. APPOINTMENT MANAGEMENT
# ---------------------------------------------------------------------------


class SmartAppointmentIn(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    doctor_name: str = Field(default="", max_length=120)
    specialization: str = Field(default="", max_length=120)
    location: str = Field(default="", max_length=160)
    visit_mode: str = Field(default="In-Person", max_length=40)
    scheduled_at: str = Field(..., min_length=8, max_length=40)
    contact_info: str = Field(default="", max_length=120)
    reminder_minutes: int = Field(default=120, ge=0, le=10080)
    status: str = Field(default="Upcoming")
    notes: str = Field(default="", max_length=400)


@router.get("/appointments")
def list_appointments(
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM appointments WHERE patient_id=? ORDER BY scheduled_at ASC",
                (patient_id,),
            ).fetchall()
        ]
    return {"appointments": rows}


@router.post("/appointments")
def create_smart_appointment(
    payload: SmartAppointmentIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    status = payload.status if payload.status in VALID_APPT_STATUSES else "Upcoming"
    apt_id = f"apt-{secrets.token_hex(5)}"
    ts = now_iso()
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO appointments
               (id, patient_id, clinician_id, title, visit_mode, scheduled_at, location, status, notes, updated_at, doctor_name, specialization, contact_info, reminder_minutes)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                apt_id,
                patient_id,
                None,
                sanitize_text(payload.title, 160),
                sanitize_text(payload.visit_mode, 40) or "In-Person",
                sanitize_text(payload.scheduled_at, 40),
                sanitize_text(payload.location, 160),
                status,
                sanitize_text(payload.notes, 400),
                ts,
                sanitize_text(payload.doctor_name, 120),
                sanitize_text(payload.specialization, 120),
                sanitize_text(payload.contact_info, 120),
                payload.reminder_minutes,
            ),
        )
        conn.execute(
            "INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)",
            (
                f"notif-{secrets.token_hex(5)}",
                patient_id,
                f"Appointment scheduled: {sanitize_text(payload.title, 80)}",
                f"Scheduled for {sanitize_text(payload.scheduled_at, 40)} ({status}).",
                "Appointment",
                "overview",
                0,
                ts,
            ),
        )
    return list_appointments(patient_id=patient_id, user=user)


@router.put("/appointments/{apt_id}")
def update_smart_appointment(
    apt_id: str,
    payload: SmartAppointmentIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    status = payload.status if payload.status in VALID_APPT_STATUSES else "Rescheduled"
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            """UPDATE appointments
               SET title=?, doctor_name=?, specialization=?, location=?, visit_mode=?, scheduled_at=?, contact_info=?, reminder_minutes=?, status=?, notes=?, updated_at=?
               WHERE id=? AND patient_id=?""",
            (
                sanitize_text(payload.title, 160),
                sanitize_text(payload.doctor_name, 120),
                sanitize_text(payload.specialization, 120),
                sanitize_text(payload.location, 160),
                sanitize_text(payload.visit_mode, 40) or "In-Person",
                sanitize_text(payload.scheduled_at, 40),
                sanitize_text(payload.contact_info, 120),
                payload.reminder_minutes,
                status,
                sanitize_text(payload.notes, 400),
                now_iso(),
                apt_id,
                patient_id,
            ),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Appointment not found.")
    return list_appointments(patient_id=patient_id, user=user)


@router.delete("/appointments/{apt_id}")
def delete_smart_appointment(
    apt_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    with sqlite_db.connect() as conn:
        conn.execute("DELETE FROM appointments WHERE id=? AND patient_id=?", (apt_id, patient_id))
    return list_appointments(patient_id=patient_id, user=user)


# ---------------------------------------------------------------------------
# 3. SMART MEDICINE REMINDER ENGINE
# ---------------------------------------------------------------------------


class MedicineScheduleIn(BaseModel):
    medicine_name: str = Field(..., min_length=1, max_length=160)
    strength: str = Field(default="", max_length=80)
    prescribed_dose: str = Field(..., min_length=1, max_length=80)
    dosage_unit: str = Field(default="tablet", max_length=40)
    route: str = Field(default="Oral", max_length=40)
    frequency: str = Field(default="Once daily", max_length=60)
    reminder_times: List[str] = Field(default_factory=lambda: ["08:00"])
    selected_days: List[str] = Field(default_factory=lambda: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    start_date: str = Field(default="")
    end_date: str = Field(default="")
    instructions: str = Field(default="", max_length=300)
    prescribing_clinician: str = Field(default="", max_length=120)
    hide_name_on_lockscreen: bool = Field(default=False)
    timezone: str = Field(default="Asia/Kolkata", max_length=60)


class SnoozeIn(BaseModel):
    minutes: int = Field(..., ge=15, le=60)


def _sync_dose_logs_for_patient(conn, patient_id: str, local_date: Optional[str] = None) -> None:
    schedules = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM medicine_schedules WHERE patient_id=? AND active=1",
            (patient_id,),
        ).fetchall()
    ]
    now_utc = datetime.now(timezone.utc)
    for sched in schedules:
        tz_name = sched.get("timezone") or "Asia/Kolkata"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        now_local = now_utc.astimezone(tz)
        today_str = local_date or now_local.strftime("%Y-%m-%d")
        weekday_short = now_local.strftime("%a")
        days = json.loads(sched.get("selected_days_json") or "[]")
        if days and weekday_short not in days:
            continue
        if sched.get("start_date") and today_str < sched["start_date"]:
            continue
        if sched.get("end_date") and today_str > sched["end_date"]:
            continue
        times = json.loads(sched.get("reminder_times_json") or "[]")
        for t in times:
            t_clean = str(t).strip()[:5]
            if len(t_clean) != 5 or ":" not in t_clean:
                continue
            scheduled_for = f"{today_str}T{t_clean}:00"
            dose_id = f"dose-{secrets.token_hex(5)}"
            conn.execute(
                """INSERT OR IGNORE INTO medicine_dose_logs
                   (id, schedule_id, patient_id, scheduled_for, status, snoozed_until, snooze_count, snooze_history_json, taken_at, delivery_status, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (dose_id, sched["id"], patient_id, scheduled_for, "Upcoming", "", 0, "[]", "", "scheduled", now_iso()),
            )
    # Mark unconfirmed doses older than 120 minutes past scheduled_for as Missed (NEVER Taken)
    open_doses = conn.execute(
        """SELECT d.*, s.timezone FROM medicine_dose_logs d
           JOIN medicine_schedules s ON d.schedule_id = s.id
           WHERE d.patient_id=? AND d.status IN ('Upcoming', 'Reminder sent', 'Snoozed')""",
        (patient_id,),
    ).fetchall()
    for d in open_doses:
        try:
            tz = ZoneInfo(d["timezone"] or "Asia/Kolkata")
        except Exception:
            tz = timezone.utc
        sched_dt = datetime.fromisoformat(d["scheduled_for"]).replace(tzinfo=tz)
        if d["status"] == "Snoozed" and d["snoozed_until"]:
            target_dt = datetime.fromisoformat(d["snoozed_until"].replace("Z", "+00:00"))
            if target_dt.tzinfo is None:
                target_dt = target_dt.replace(tzinfo=tz)
        else:
            target_dt = sched_dt
        if now_utc - target_dt.astimezone(timezone.utc) > timedelta(minutes=120):
            conn.execute(
                "UPDATE medicine_dose_logs SET status='Missed', updated_at=? WHERE id=?",
                (now_iso(), d["id"]),
            )


@router.get("/medicine-reminders")
def get_medicine_reminders(
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        _sync_dose_logs_for_patient(conn, patient_id)
        schedules = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM medicine_schedules WHERE patient_id=? AND active=1 ORDER BY created_at DESC",
                (patient_id,),
            ).fetchall()
        ]
        doses = [
            dict(r)
            for r in conn.execute(
                """SELECT d.*, s.medicine_name, s.strength, s.prescribed_dose, s.dosage_unit, s.route, s.instructions, s.hide_name_on_lockscreen, s.timezone
                   FROM medicine_dose_logs d
                   JOIN medicine_schedules s ON d.schedule_id = s.id
                   WHERE d.patient_id=?
                   ORDER BY d.scheduled_for DESC LIMIT 100""",
                (patient_id,),
            ).fetchall()
        ]
    return {"schedules": schedules, "doses": doses}


@router.post("/medicine-reminders/schedules")
def create_medicine_schedule(
    payload: MedicineScheduleIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    clean_times = sorted({str(t).strip()[:5] for t in payload.reminder_times if len(str(t).strip()) >= 4}) or ["08:00"]
    sched_id = f"sched-{secrets.token_hex(5)}"
    ts = now_iso()
    start_date = sanitize_text(payload.start_date, 20) or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with sqlite_db.connect() as conn:
        conn.execute(
            """INSERT INTO medicine_schedules
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                sched_id,
                patient_id,
                sanitize_text(payload.medicine_name, 160),
                sanitize_text(payload.strength, 80),
                sanitize_text(payload.prescribed_dose, 80),
                sanitize_text(payload.dosage_unit, 40) or "tablet",
                sanitize_text(payload.route, 40) or "Oral",
                sanitize_text(payload.frequency, 60) or "Once daily",
                json.dumps(clean_times),
                json.dumps(payload.selected_days or ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]),
                start_date,
                sanitize_text(payload.end_date, 20),
                sanitize_text(payload.instructions, 300),
                sanitize_text(payload.prescribing_clinician, 120),
                1 if payload.hide_name_on_lockscreen else 0,
                sanitize_text(payload.timezone, 60) or "Asia/Kolkata",
                1,
                ts,
                ts,
            ),
        )
    return get_medicine_reminders(patient_id=patient_id, user=user)


@router.delete("/medicine-reminders/schedules/{schedule_id}")
def delete_medicine_schedule(
    schedule_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    with sqlite_db.connect() as conn:
        conn.execute("UPDATE medicine_schedules SET active=0, updated_at=? WHERE id=? AND patient_id=?", (now_iso(), schedule_id, patient_id))
    return get_medicine_reminders(patient_id=patient_id, user=user)


@router.post("/medicine-reminders/doses/{dose_id}/take")
def confirm_dose_taken(
    dose_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            """UPDATE medicine_dose_logs
               SET status='Taken', taken_at=?, snoozed_until='', delivery_status='confirmed', updated_at=?
               WHERE id=? AND patient_id=?""",
            (ts, ts, dose_id, patient_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Scheduled dose not found.")
    return get_medicine_reminders(patient_id=patient_id, user=user)


@router.post("/medicine-reminders/doses/{dose_id}/snooze")
def snooze_dose(
    dose_id: str,
    payload: SnoozeIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    if payload.minutes not in (15, 30, 60):
        raise HTTPException(status_code=400, detail="Snooze must be 15, 30, or 60 minutes.")
    ts = now_iso()
    snooze_until = (datetime.now(timezone.utc) + timedelta(minutes=payload.minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT snooze_history_json, snooze_count FROM medicine_dose_logs WHERE id=? AND patient_id=?",
            (dose_id, patient_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Scheduled dose not found.")
        hist = json.loads(row["snooze_history_json"] or "[]")
        hist.append({"snoozed_at": ts, "minutes": payload.minutes, "snoozed_until": snooze_until})
        conn.execute(
            """UPDATE medicine_dose_logs
               SET status='Snoozed', snoozed_until=?, snooze_count=?, snooze_history_json=?, updated_at=?
               WHERE id=? AND patient_id=?""",
            (snooze_until, int(row["snooze_count"] or 0) + 1, json.dumps(hist), ts, dose_id, patient_id),
        )
    return get_medicine_reminders(patient_id=patient_id, user=user)


@router.post("/medicine-reminders/doses/{dose_id}/skip")
def skip_dose(
    dose_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "UPDATE medicine_dose_logs SET status='Skipped', updated_at=? WHERE id=? AND patient_id=?",
            (ts, dose_id, patient_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Scheduled dose not found.")
    return get_medicine_reminders(patient_id=patient_id, user=user)


# ---------------------------------------------------------------------------
# 4. EMERGENCY CONTACTS VERIFICATION & EMERGENCY SOS
# ---------------------------------------------------------------------------


class SosTriggerIn(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_status: str = Field(default="unavailable")
    note: str = Field(default="", max_length=240)


@router.post("/emergency-contacts/{contact_id}/verify")
def verify_emergency_contact(
    contact_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "UPDATE emergency_contacts SET verified=1, verified_at=?, updated_at=? WHERE id=? AND patient_id=?",
            (ts, ts, contact_id, patient_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Emergency contact not found.")
    log_audit(user["sub"], user["role"], "verify_emergency_contact", "emergency_contacts", contact_id, patient_id, "allowed")
    return {"verified": True, "contact_id": contact_id, "verified_at": ts}


@router.get("/sos/history")
def get_sos_history(
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM emergency_sos_events WHERE patient_id=? ORDER BY triggered_at DESC LIMIT 25",
                (patient_id,),
            ).fetchall()
        ]
    return {"events": events}


@router.post("/sos/trigger")
def trigger_emergency_sos(
    payload: SosTriggerIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    ts = now_iso()
    loc_status = payload.location_status if payload.location_status in ("shared", "permission_denied", "unavailable") else "unavailable"
    lat = payload.latitude if loc_status == "shared" else None
    lon = payload.longitude if loc_status == "shared" else None

    with sqlite_db.connect() as conn:
        profile = conn.execute("SELECT full_name, blood_group FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
        contact_row = conn.execute("SELECT primary_phone FROM patient_contacts WHERE patient_id=?", (patient_id,)).fetchone()
        verified_contacts = [
            dict(r)
            for r in conn.execute(
                "SELECT id, contact_name, relationship, primary_phone FROM emergency_contacts WHERE patient_id=? AND archived=0 AND can_receive_alerts=1 AND verified=1 ORDER BY priority_order ASC",
                (patient_id,),
            ).fetchall()
        ]
        unverified_count = conn.execute(
            "SELECT COUNT(*) FROM emergency_contacts WHERE patient_id=? AND archived=0 AND verified=0",
            (patient_id,),
        ).fetchone()[0]

        has_sms_provider = bool(os.getenv("TWILIO_ACCOUNT_SID") or os.getenv("SOS_WEBHOOK_URL"))
        delivery_results = []
        for c in verified_contacts:
            delivery_results.append({
                "contact_id": c["id"],
                "contact_name": c["contact_name"],
                "primary_phone": c["primary_phone"],
                "channel": "sms",
                "status": "queued" if has_sms_provider else "provider_not_configured",
                "reason": "" if has_sms_provider else "External SMS/messaging provider is not configured on this server; use direct phone call fallback.",
            })

        summary = {
            "patient_name": profile["full_name"] if profile else patient_id,
            "blood_group": profile["blood_group"] if profile else "",
            "callback_phone": contact_row["primary_phone"] if contact_row else "",
            "event_time": ts,
            "location_status": loc_status,
            "latitude": lat,
            "longitude": lon,
            "note": sanitize_text(payload.note, 240),
            "unverified_contacts_skipped": unverified_count,
        }
        sos_id = f"sos-{secrets.token_hex(5)}"
        conn.execute(
            "INSERT INTO emergency_sos_events VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                sos_id,
                patient_id,
                user["sub"],
                ts,
                lat,
                lon,
                loc_status,
                json.dumps(summary),
                json.dumps(delivery_results),
                "provider_not_configured" if not has_sms_provider else "dispatched",
            ),
        )
        conn.execute(
            "INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)",
            (
                f"notif-{secrets.token_hex(5)}",
                patient_id,
                "Emergency SOS Event Recorded",
                f"SOS triggered at {ts}. Verified contacts notified: {len(verified_contacts)} (SMS provider: {'active' if has_sms_provider else 'not configured'}).",
                "Emergency",
                "profile",
                0,
                ts,
            ),
        )
    log_audit(user["sub"], user["role"], "trigger_sos", "emergency_sos_events", sos_id, patient_id, "allowed")
    return {
        "sos_id": sos_id,
        "triggered_at": ts,
        "provider_configured": has_sms_provider,
        "summary": summary,
        "delivery_results": delivery_results,
    }


# ---------------------------------------------------------------------------
# 5. QR-BASED PATIENT MEDICAL PROFILE
# ---------------------------------------------------------------------------


class QrTokenCreateIn(BaseModel):
    mode: str = Field(default="emergency_basic")
    label: str = Field(default="", max_length=120)
    allowed_fields: List[str] = Field(
        default_factory=lambda: ["name", "blood_group", "allergies", "conditions", "emergency_contacts"]
    )
    expires_hours: int = Field(default=24, ge=1, le=720)
    max_uses: int = Field(default=5, ge=1, le=100)


@router.get("/qr/tokens")
def list_qr_tokens(
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="read")
    with sqlite_db.connect() as conn:
        tokens = [
            dict(r)
            for r in conn.execute(
                "SELECT id, patient_id, mode, label, allowed_fields_json, max_uses, use_count, expires_at, revoked, created_at FROM qr_share_tokens WHERE patient_id=? ORDER BY created_at DESC",
                (patient_id,),
            ).fetchall()
        ]
        logs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM qr_access_logs WHERE patient_id=? ORDER BY accessed_at DESC LIMIT 40",
                (patient_id,),
            ).fetchall()
        ]
    return {"tokens": tokens, "access_logs": logs}


@router.post("/qr/tokens")
def create_qr_token(
    payload: QrTokenCreateIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    mode = payload.mode if payload.mode in ("emergency_basic", "clinician_full") else "emergency_basic"
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_qr_token(raw_token)
    token_id = f"qr-{secrets.token_hex(5)}"
    ts = now_iso()
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_fields = [f for f in payload.allowed_fields if f in VALID_EMERGENCY_QR_FIELDS]
    if not clean_fields:
        clean_fields = ["name", "blood_group", "emergency_contacts"]

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO qr_share_tokens VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                token_id,
                token_hash,
                patient_id,
                mode,
                sanitize_text(payload.label, 120) or ("Emergency Medical Card" if mode == "emergency_basic" else "Clinician Full Access"),
                json.dumps(clean_fields),
                payload.max_uses,
                0,
                expires_at,
                0,
                ts,
            ),
        )
    log_audit(user["sub"], user["role"], "create_qr_token", "qr_share_tokens", token_id, patient_id, "allowed")
    qr_payload_url = f"http://127.0.0.1:8123/#/qr-view?t={raw_token}"
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(qr_payload_url)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = BytesIO()
    img.save(buf)
    qr_svg = buf.getvalue().decode("utf-8")
    return {
        "token_id": token_id,
        "token": raw_token,
        "mode": mode,
        "expires_at": expires_at,
        "max_uses": payload.max_uses,
        "share_url": f"#/qr-view?t={raw_token}",
        "qr_svg": qr_svg,
    }


@router.post("/qr/tokens/{token_id}/revoke")
def revoke_qr_token(
    token_id: str,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "UPDATE qr_share_tokens SET revoked=1 WHERE id=? AND patient_id=?",
            (token_id, patient_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="QR token not found.")
    log_audit(user["sub"], user["role"], "revoke_qr_token", "qr_share_tokens", token_id, patient_id, "allowed")
    return {"revoked": True, "token_id": token_id}


def _log_qr_access(conn, token_id: str, patient_id: str, mode: str, user: Optional[Dict[str, str]], outcome: str) -> None:
    conn.execute(
        "INSERT INTO qr_access_logs VALUES (?,?,?,?,?,?,?,?)",
        (
            f"qlog-{secrets.token_hex(5)}",
            token_id,
            patient_id,
            mode,
            user["sub"] if user else "anonymous",
            user["role"] if user else "anonymous",
            outcome,
            now_iso(),
        ),
    )
    conn.commit()


@router.get("/qr/resolve")
def resolve_qr_token(
    token: str = Query(..., min_length=12),
    user: Optional[Dict[str, str]] = Depends(_optional_user),
) -> dict:
    token_hash = _hash_qr_token(token.strip())
    with sqlite_db.connect() as conn:
        trow = conn.execute("SELECT * FROM qr_share_tokens WHERE token_hash=?", (token_hash,)).fetchone()
        if not trow:
            raise HTTPException(status_code=404, detail="QR access token is invalid or unrecognized.")
        t = dict(trow)
        patient_id = t["patient_id"]
        mode = t["mode"]

        if t["revoked"]:
            _log_qr_access(conn, t["id"], patient_id, mode, user, "denied_revoked")
            raise HTTPException(status_code=410, detail="This QR access session has been revoked by the patient.")

        exp_dt = datetime.fromisoformat(t["expires_at"].replace("Z", "+00:00"))
        if datetime.now(timezone.utc) > exp_dt:
            _log_qr_access(conn, t["id"], patient_id, mode, user, "denied_expired")
            raise HTTPException(status_code=410, detail="This QR access session has expired.")

        if int(t["use_count"]) >= int(t["max_uses"]):
            _log_qr_access(conn, t["id"], patient_id, mode, user, "denied_limit")
            raise HTTPException(status_code=410, detail="This QR access session has reached its maximum scan limit.")

        if mode in FICTIONAL_DEMO_QR_DATASETS:
            conn.execute("UPDATE qr_share_tokens SET use_count = use_count + 1 WHERE id=?", (t["id"],))
            _log_qr_access(conn, t["id"], patient_id, mode, user, "allowed_demo")
            return {"mode": mode, "expires_at": t["expires_at"], **FICTIONAL_DEMO_QR_DATASETS[mode]}

        if mode == "clinician_full":
            if not user:
                _log_qr_access(conn, t["id"], patient_id, mode, user, "denied_auth")
                raise HTTPException(status_code=401, detail="Clinician authentication is required to view full medical records.")
            if user.get("role") != "clinician":
                _log_qr_access(conn, t["id"], patient_id, mode, user, "denied_role")
                raise HTTPException(status_code=403, detail="Verified clinician role is required for full QR medical access.")

            conn.execute("UPDATE qr_share_tokens SET use_count = use_count + 1 WHERE id=?", (t["id"],))
            _log_qr_access(conn, t["id"], patient_id, mode, user, "allowed")
            conn.execute(
                "INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)",
                (
                    f"notif-{secrets.token_hex(5)}",
                    patient_id,
                    "Clinician accessed your Medical QR",
                    f"Clinician ({user.get('email')}) opened your QR sharing session.",
                    "Access",
                    "profile",
                    0,
                    now_iso(),
                ),
            )
            profile = dict(conn.execute("SELECT * FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone() or {})
            allergies = [dict(r) for r in conn.execute("SELECT * FROM allergies WHERE patient_id=?", (patient_id,)).fetchall()]
            conditions = [dict(r) for r in conn.execute("SELECT * FROM conditions WHERE patient_id=?", (patient_id,)).fetchall()]
            medications = [dict(r) for r in conn.execute("SELECT * FROM medications WHERE patient_id=?", (patient_id,)).fetchall()]
            vitals = [dict(r) for r in conn.execute("SELECT * FROM vital_measurements WHERE patient_id=? ORDER BY measured_at DESC LIMIT 20", (patient_id,)).fetchall()]
            glucose = [dict(r) for r in conn.execute("SELECT * FROM glucose_readings WHERE patient_id=? ORDER BY measured_at DESC LIMIT 20", (patient_id,)).fetchall()]
            documents = [dict(r) for r in conn.execute("SELECT id, file_name, category, uploaded_at, processing_status, provenance FROM medical_documents WHERE patient_id=? ORDER BY uploaded_at DESC", (patient_id,)).fetchall()]
            appointments = [dict(r) for r in conn.execute("SELECT * FROM appointments WHERE patient_id=? ORDER BY scheduled_at DESC", (patient_id,)).fetchall()]
            observations = [dict(r) for r in conn.execute("SELECT * FROM risk_observations WHERE patient_id=?", (patient_id,)).fetchall()]
            follow_ups = [dict(r) for r in conn.execute("SELECT * FROM follow_ups WHERE patient_id=?", (patient_id,)).fetchall()]
            return {
                "mode": "clinician_full",
                "patient": profile,
                "allergies": allergies,
                "conditions": conditions,
                "medications": medications,
                "vitals": vitals,
                "glucose": glucose,
                "documents": documents,
                "appointments": appointments,
                "risk_observations": observations,
                "recommendations": follow_ups,
            }

        # mode == emergency_basic: return ONLY opted-in fields
        conn.execute("UPDATE qr_share_tokens SET use_count = use_count + 1 WHERE id=?", (t["id"],))
        _log_qr_access(conn, t["id"], patient_id, mode, user, "allowed")
        allowed = set(json.loads(t["allowed_fields_json"] or "[]"))
        profile = dict(conn.execute("SELECT full_name, date_of_birth, blood_group FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone() or {})
        out: Dict[str, Any] = {"mode": "emergency_basic", "allowed_fields": sorted(allowed), "expires_at": t["expires_at"]}
        if "name" in allowed:
            out["name"] = profile.get("full_name", "")
        if "dob" in allowed:
            out["dob"] = profile.get("date_of_birth", "")
        if "blood_group" in allowed:
            out["blood_group"] = profile.get("blood_group", "")
        if "allergies" in allowed:
            out["allergies"] = [
                dict(r)
                for r in conn.execute("SELECT substance, reaction, severity FROM allergies WHERE patient_id=?", (patient_id,)).fetchall()
            ]
        if "conditions" in allowed:
            out["conditions"] = [
                dict(r)
                for r in conn.execute("SELECT condition_name, status, clinical_notes FROM conditions WHERE patient_id=?", (patient_id,)).fetchall()
            ]
        if "emergency_contacts" in allowed:
            out["emergency_contacts"] = [
                dict(r)
                for r in conn.execute("SELECT contact_name, relationship, primary_phone, verified FROM emergency_contacts WHERE patient_id=? AND archived=0 ORDER BY priority_order ASC", (patient_id,)).fetchall()
            ]
        if "medical_alerts" in allowed:
            mh = conn.execute("SELECT blood_transfusion_pref, summary_notes FROM medical_histories WHERE patient_id=?", (patient_id,)).fetchone()
            out["medical_alerts"] = dict(mh) if mh else {}
        return out


# ---------------------------------------------------------------------------
# 6. PROFILE PHOTO UPLOAD & 3-MODE DEMO QR (FICTIONAL DEMO DATASETS)
# ---------------------------------------------------------------------------


@router.post("/profile/photo")
async def upload_profile_photo(
    file: UploadFile = File(...),
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    content_type = (file.content_type or "").lower()
    ext_map = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/webp": ".webp"}
    if content_type not in ext_map:
        raise HTTPException(status_code=400, detail="Only PNG, JPEG, or WEBP images are supported.")
    data = await file.read()
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Profile photo must be under 2 MB.")
    filename = f"{patient_id}_{secrets.token_hex(6)}{ext_map[content_type]}"
    dest = PHOTO_DIR / filename
    dest.write_bytes(data)
    photo_url = f"/api/smart/profile/photo/{filename}"
    with sqlite_db.connect() as conn:
        conn.execute("UPDATE patient_profiles SET photo_url=?, updated_at=? WHERE patient_id=?", (photo_url, now_iso(), patient_id))
    log_audit(user["sub"], user["role"], "upload_profile_photo", "patient_profiles", patient_id, patient_id, "allowed")
    return {"photo_url": photo_url}


@router.get("/profile/photo/{filename}")
def get_profile_photo(filename: str, user: Dict[str, str] = Depends(get_media_user)) -> FileResponse:
    safe_name = Path(filename).name
    photo_url = f"/api/smart/profile/photo/{safe_name}"
    with sqlite_db.connect() as conn:
        row = conn.execute(
            "SELECT patient_id FROM patient_profiles WHERE photo_url = ? LIMIT 1",
            (photo_url,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Photo not found.")
    check_patient_access(user, row["patient_id"], mode="read")
    target = (PHOTO_DIR / safe_name).resolve()
    if not target.is_relative_to(PHOTO_DIR.resolve()) or not target.is_file():
        raise HTTPException(status_code=404, detail="Photo not found.")
    return FileResponse(str(target))


class DemoQrCreateIn(BaseModel):
    mode: str = Field(default="emergency_qr")
    expires_minutes: int = Field(default=30, ge=5, le=1440)


FICTIONAL_DEMO_QR_DATASETS: Dict[str, Dict[str, Any]] = {
    "emergency_qr": {
        "demo_notice": "FICTIONAL DEMO DATA — Generated for Emergency QR demonstration. Does not expose real patient records.",
        "title": "Emergency QR (Basic Information)",
        "patient": {
            "full_name": "Rohan Kulkarni (Fictional Demo)",
            "patient_id": "DEMO-EM-101",
            "blood_group": "B+",
            "date_of_birth": "1990-06-15",
        },
        "allergies": [
            {"substance": "Sulfa Drugs", "reaction": "Hives", "severity": "Moderate"},
            {"substance": "Peanuts", "reaction": "Swelling", "severity": "Severe"},
        ],
        "emergency_contacts": [
            {"name": "Ananya Kulkarni (Fictional)", "relationship": "Spouse", "phone": "+91-90000-11101"},
            {"name": "Vikram Kulkarni (Fictional)", "relationship": "Brother", "phone": "+91-90000-11102"},
        ],
    },
    "doctor_qr": {
        "demo_notice": "FICTIONAL DEMO DATA — Generated for Doctor Access QR demonstration. Does not expose real patient records.",
        "title": "Doctor Access QR (Full Demo Profile)",
        "patient": {
            "full_name": "Priya Nair (Fictional Demo)",
            "patient_id": "DEMO-DR-202",
            "blood_group": "O+",
            "height_cm": 164,
            "weight_kg": 61,
            "bmi": 22.7,
        },
        "medicines": [
            {"name": "Example Tablet M", "dose": "500 mg", "schedule": "Once daily after dinner"},
            {"name": "Example Vitamin D3", "dose": "1000 IU", "schedule": "Once daily morning"},
        ],
        "lab_reports": [
            {"test": "HbA1c (Demo)", "value": "6.1 %", "date": "2026-11-10"},
            {"test": "Hemoglobin (Demo)", "value": "12.8 g/dL", "date": "2026-11-10"},
        ],
        "medical_history": ["Hypothyroidism (controlled, demo)", "Seasonal allergic rhinitis (demo)"],
    },
    "history_qr": {
        "demo_notice": "FICTIONAL DEMO DATA — Generated for Medical History QR demonstration. Does not expose real patient records.",
        "title": "Medical History QR (History Only)",
        "patient": {
            "full_name": "Arjun Mehta (Fictional Demo)",
            "patient_id": "DEMO-HX-303",
        },
        "previous_conditions": ["Appendicitis (2018, resolved — demo)", "Mild lumbar strain (2023 — demo)"],
        "surgeries": ["Laparoscopic Appendectomy (2018 — Fictional Hospital)"],
        "treatments": ["Physiotherapy (6 weeks, 2023 — demo)"],
        "medical_records": ["Discharge_Summary_2018_DEMO.pdf", "Ortho_Physio_Note_2023_DEMO.pdf"],
    },
}


@router.post("/qr/demo")
def create_demo_qr(
    payload: DemoQrCreateIn,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, patient_id, mode="write")
    mode = payload.mode if payload.mode in FICTIONAL_DEMO_QR_DATASETS else "emergency_qr"
    raw_token = secrets.token_urlsafe(24)
    token_hash = _hash_qr_token(raw_token)
    token_id = f"qrdemo-{secrets.token_hex(5)}"
    ts = now_iso()
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=payload.expires_minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO qr_share_tokens VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                token_id,
                token_hash,
                patient_id,
                mode,
                FICTIONAL_DEMO_QR_DATASETS[mode]["title"],
                json.dumps(["demo"]),
                50,
                0,
                expires_at,
                0,
                ts,
            ),
        )
    share_url = f"#/qr-view?t={raw_token}"
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(f"http://127.0.0.1:8123/{share_url}")
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = BytesIO()
    img.save(buf)
    return {
        "token_id": token_id,
        "token": raw_token,
        "mode": mode,
        "expires_at": expires_at,
        "share_url": share_url,
        "qr_svg": buf.getvalue().decode("utf-8"),
        "demo_notice": FICTIONAL_DEMO_QR_DATASETS[mode]["demo_notice"],
    }
