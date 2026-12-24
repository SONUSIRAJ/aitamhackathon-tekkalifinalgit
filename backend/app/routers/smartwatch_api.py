"""
Smartwatch Connectivity API Router.

Persists per-patient smartwatch sessions, vital safety thresholds, SOS settings,
latest activity/sleep/SpO2 snapshots, tablet reminders, and medication logs in SQLite.
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db.sqlite_db import now_iso, sqlite_db
from app.services.security import (
    check_patient_access,
    get_current_user,
    log_audit,
    resolve_patient_id_for_user,
    sanitize_text,
)

router = APIRouter(prefix="/api/smartwatch", tags=["smartwatch"])

DEFAULT_LOW_BPM = 50
DEFAULT_HIGH_BPM = 120
DEFAULT_LOW_SPO2 = 92
DEFAULT_STEP_GOAL = 8000
DEFAULT_SOS_SECONDS = 20
ALLOWED_SOS_WINDOWS = (15, 20, 30)
_HHMM_RE = re.compile(r"^\d{2}:\d{2}$")


class SmartwatchSessionIn(BaseModel):
    recorded_at: Optional[str] = None
    mode: str = Field(default="watch", max_length=60)
    avg_bpm: Optional[int] = Field(default=None, ge=30, le=250)
    min_bpm: Optional[int] = Field(default=None, ge=30, le=250)
    max_bpm: Optional[int] = Field(default=None, ge=30, le=250)
    spo2_pct: Optional[int] = Field(default=None, ge=50, le=100)
    status: str = Field(default="normal", max_length=40)
    signal_quality: str = Field(default="Smartwatch BLE", max_length=60)
    notes: str = Field(default="", max_length=300)


class SmartwatchSettingsIn(BaseModel):
    low_bpm: Optional[int] = Field(default=None, ge=35, le=220)
    high_bpm: Optional[int] = Field(default=None, ge=36, le=220)
    low_spo2: Optional[int] = Field(default=None, ge=70, le=99)
    step_goal: Optional[int] = Field(default=None, ge=500, le=100000)
    sos_response_seconds: Optional[int] = None
    sos_contact_name: Optional[str] = Field(default=None, max_length=60)
    sos_contact_phone: Optional[str] = Field(default=None, max_length=30)


class SmartwatchMetricsPatchIn(BaseModel):
    activity: Optional[Dict[str, Any]] = None
    sleep: Optional[Dict[str, Any]] = None
    spo2: Optional[Dict[str, Any]] = None
    step_goal: Optional[int] = Field(default=None, ge=500, le=100000)


class SmartwatchReminderIn(BaseModel):
    medicine: str = Field(min_length=1, max_length=120)
    time: str = Field(min_length=5, max_length=5)
    instruction: str = Field(default="After Food", max_length=80)
    enabled: bool = True


class SmartwatchReminderPatchIn(BaseModel):
    medicine: Optional[str] = Field(default=None, min_length=1, max_length=120)
    time: Optional[str] = Field(default=None, min_length=5, max_length=5)
    instruction: Optional[str] = Field(default=None, max_length=80)
    enabled: Optional[bool] = None


class SmartwatchMedLogIn(BaseModel):
    reminder_id: str = Field(default="", max_length=80)
    sent_at: Optional[str] = None
    confirmed_at: Optional[str] = None
    medicine: str = Field(min_length=1, max_length=120)
    instruction: str = Field(default="", max_length=80)
    method: str = Field(default="Taken (On Screen)", max_length=60)
    status: str = Field(default="Taken", max_length=30)


def _resolve_pid(user: Dict[str, str], requested_patient_id: Optional[str]) -> str:
    pid = resolve_patient_id_for_user(user, requested_patient_id, "")
    if not pid:
        raise HTTPException(status_code=400, detail="patient_id is required for this account.")
    return pid


def _parse_json_or_none(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _ensure_settings_row(conn, patient_id: str) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM smartwatch_settings WHERE patient_id = ?", (patient_id,)).fetchone()
    if not row:
        ts = now_iso()
        conn.execute(
            """
            INSERT INTO smartwatch_settings (
                patient_id, low_bpm, high_bpm, low_spo2, step_goal,
                sos_response_seconds, sos_contact_name, sos_contact_phone,
                latest_activity_json, latest_sleep_json, latest_spo2_json, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,NULL,NULL,NULL,?)
            """,
            (
                patient_id,
                DEFAULT_LOW_BPM,
                DEFAULT_HIGH_BPM,
                DEFAULT_LOW_SPO2,
                DEFAULT_STEP_GOAL,
                DEFAULT_SOS_SECONDS,
                "",
                "",
                ts,
            ),
        )
        row = conn.execute("SELECT * FROM smartwatch_settings WHERE patient_id = ?", (patient_id,)).fetchone()
    return dict(row)


def _serialize_session(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "recordedAt": row["recorded_at"],
        "mode": row["mode"],
        "avgBpm": row["avg_bpm"],
        "minBpm": row["min_bpm"],
        "maxBpm": row["max_bpm"],
        "spo2Pct": row["spo2_pct"],
        "status": row["status"],
        "signalQuality": row["signal_quality"] or "",
        "notes": row["notes"] or "",
    }


def _serialize_reminder(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "medicine": row["medicine"],
        "time": row["time_hhmm"],
        "instruction": row["instruction"] or "After Food",
        "enabled": bool(row["enabled"]),
        "createdAt": row["created_at"],
    }


def _serialize_med_log(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "reminderId": row["reminder_id"] or "",
        "sentAt": row["sent_at"],
        "confirmedAt": row["confirmed_at"],
        "medicine": row["medicine"],
        "instruction": row["instruction"] or "",
        "method": row["method"],
        "status": row["status"],
    }


def _serialize_settings(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "thresholds": {
            "lowBpm": int(row["low_bpm"]),
            "highBpm": int(row["high_bpm"]),
            "lowSpo2": int(row["low_spo2"]),
        },
        "sosConfig": {
            "responseSeconds": int(row["sos_response_seconds"])
            if int(row["sos_response_seconds"]) in ALLOWED_SOS_WINDOWS
            else DEFAULT_SOS_SECONDS,
            "contactName": row["sos_contact_name"] or "",
            "contactPhone": row["sos_contact_phone"] or "",
        },
        "metrics": {
            "activity": _parse_json_or_none(row.get("latest_activity_json")),
            "sleep": _parse_json_or_none(row.get("latest_sleep_json")),
            "spo2": _parse_json_or_none(row.get("latest_spo2_json")),
            "stepGoal": int(row["step_goal"]),
        },
    }


@router.get("/state")
def get_smartwatch_state(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="read")

    with sqlite_db.connect() as conn:
        settings_row = _ensure_settings_row(conn, resolved_pid)
        sessions = [
            _serialize_session(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_sessions WHERE patient_id = ? ORDER BY recorded_at DESC LIMIT 50",
                (resolved_pid,),
            ).fetchall()
        ]
        reminders = [
            _serialize_reminder(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_reminders WHERE patient_id = ? ORDER BY time_hhmm ASC, created_at DESC",
                (resolved_pid,),
            ).fetchall()
        ]
        med_logs = [
            _serialize_med_log(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_medication_logs WHERE patient_id = ? ORDER BY confirmed_at DESC LIMIT 50",
                (resolved_pid,),
            ).fetchall()
        ]

    serialized_settings = _serialize_settings(settings_row)
    return {
        "patient_id": resolved_pid,
        "history": sessions,
        "reminders": reminders,
        "medLog": med_logs,
        **serialized_settings,
    }


@router.post("/sessions")
def create_smartwatch_session(
    payload: SmartwatchSessionIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    if payload.avg_bpm is None and payload.spo2_pct is None:
        raise HTTPException(status_code=400, detail="Provide at least avg_bpm or spo2_pct.")

    session_id = f"sw-{secrets.token_hex(6)}"
    recorded_at = sanitize_text(payload.recorded_at, 40) or now_iso()
    mode = sanitize_text(payload.mode, 60) or "watch"
    status = sanitize_text(payload.status, 40) or "normal"
    signal_quality = sanitize_text(payload.signal_quality, 60) or "Smartwatch BLE"
    notes = sanitize_text(payload.notes, 300)

    with sqlite_db.connect() as conn:
        conn.execute(
            """
            INSERT INTO smartwatch_sessions (
                id, patient_id, recorded_at, mode, avg_bpm, min_bpm, max_bpm,
                spo2_pct, status, signal_quality, notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                session_id,
                resolved_pid,
                recorded_at,
                mode,
                payload.avg_bpm,
                payload.min_bpm,
                payload.max_bpm,
                payload.spo2_pct,
                status,
                signal_quality,
                notes,
            ),
        )
        # Mirror summarized HR / SpO2 reading into vital_measurements in the same transaction
        vit_id = f"vit-{secrets.token_hex(5)}"
        conn.execute(
            "INSERT INTO vital_measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                vit_id,
                resolved_pid,
                recorded_at,
                None,
                None,
                None,
                None,
                None,
                payload.avg_bpm,
                payload.spo2_pct,
                None,
                None,
                "validated_device",
                signal_quality,
                "BLE Watch Telemetry",
                notes or f"Logged from Smartwatch ({mode})",
            ),
        )
        row = conn.execute("SELECT * FROM smartwatch_sessions WHERE id = ?", (session_id,)).fetchone()

    log_audit(user["sub"], user["role"], "smartwatch_session_saved", "smartwatch_sessions", session_id, resolved_pid, "allowed")
    return {"session": _serialize_session(row), "vital_id": vit_id}


@router.delete("/sessions")
def clear_smartwatch_sessions(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        cur = conn.execute("DELETE FROM smartwatch_sessions WHERE patient_id = ?", (resolved_pid,))
    return {"ok": True, "deleted": cur.rowcount, "history": []}


@router.put("/settings")
def update_smartwatch_settings(
    payload: SmartwatchSettingsIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")

    with sqlite_db.connect() as conn:
        current = _ensure_settings_row(conn, resolved_pid)
        low_bpm = payload.low_bpm if payload.low_bpm is not None else int(current["low_bpm"])
        high_bpm = payload.high_bpm if payload.high_bpm is not None else int(current["high_bpm"])
        if low_bpm >= high_bpm:
            raise HTTPException(status_code=400, detail="Low HR limit must be lower than High HR limit.")
        low_spo2 = payload.low_spo2 if payload.low_spo2 is not None else int(current["low_spo2"])
        step_goal = payload.step_goal if payload.step_goal is not None else int(current["step_goal"])
        sos_seconds = (
            payload.sos_response_seconds
            if payload.sos_response_seconds in ALLOWED_SOS_WINDOWS
            else int(current["sos_response_seconds"])
        )
        sos_name = (
            sanitize_text(payload.sos_contact_name, 60)
            if payload.sos_contact_name is not None
            else (current["sos_contact_name"] or "")
        )
        sos_phone = (
            sanitize_text(payload.sos_contact_phone, 30)
            if payload.sos_contact_phone is not None
            else (current["sos_contact_phone"] or "")
        )
        conn.execute(
            """
            UPDATE smartwatch_settings
            SET low_bpm = ?, high_bpm = ?, low_spo2 = ?, step_goal = ?,
                sos_response_seconds = ?, sos_contact_name = ?, sos_contact_phone = ?, updated_at = ?
            WHERE patient_id = ?
            """,
            (low_bpm, high_bpm, low_spo2, step_goal, sos_seconds, sos_name, sos_phone, now_iso(), resolved_pid),
        )
        updated = dict(conn.execute("SELECT * FROM smartwatch_settings WHERE patient_id = ?", (resolved_pid,)).fetchone())

    return _serialize_settings(updated)


@router.patch("/metrics")
def patch_smartwatch_metrics(
    payload: SmartwatchMetricsPatchIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")

    with sqlite_db.connect() as conn:
        current = _ensure_settings_row(conn, resolved_pid)
        activity_json = json.dumps(payload.activity) if payload.activity is not None else current.get("latest_activity_json")
        sleep_json = json.dumps(payload.sleep) if payload.sleep is not None else current.get("latest_sleep_json")
        spo2_json = json.dumps(payload.spo2) if payload.spo2 is not None else current.get("latest_spo2_json")
        step_goal = payload.step_goal if payload.step_goal is not None else int(current["step_goal"])
        conn.execute(
            """
            UPDATE smartwatch_settings
            SET latest_activity_json = ?, latest_sleep_json = ?, latest_spo2_json = ?, step_goal = ?, updated_at = ?
            WHERE patient_id = ?
            """,
            (activity_json, sleep_json, spo2_json, step_goal, now_iso(), resolved_pid),
        )
        updated = dict(conn.execute("SELECT * FROM smartwatch_settings WHERE patient_id = ?", (resolved_pid,)).fetchone())

    return {"metrics": _serialize_settings(updated)["metrics"]}


@router.post("/reminders")
def create_smartwatch_reminder(
    payload: SmartwatchReminderIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    if not _HHMM_RE.match(payload.time.strip()):
        raise HTTPException(status_code=400, detail="Time must be in HH:MM format.")

    rem_id = f"rem-{secrets.token_hex(5)}"
    med = sanitize_text(payload.medicine, 120)
    inst = sanitize_text(payload.instruction, 80) or "After Food"
    ts = now_iso()

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO smartwatch_reminders (id, patient_id, medicine, time_hhmm, instruction, enabled, created_at) VALUES (?,?,?,?,?,?,?)",
            (rem_id, resolved_pid, med, payload.time.strip(), inst, 1 if payload.enabled else 0, ts),
        )
        reminders = [
            _serialize_reminder(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_reminders WHERE patient_id = ? ORDER BY time_hhmm ASC, created_at DESC",
                (resolved_pid,),
            ).fetchall()
        ]
    return {"reminders": reminders}


@router.patch("/reminders/{reminder_id}")
def update_smartwatch_reminder(
    reminder_id: str,
    payload: SmartwatchReminderPatchIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")

    with sqlite_db.connect() as conn:
        existing = conn.execute(
            "SELECT * FROM smartwatch_reminders WHERE id = ? AND patient_id = ?",
            (reminder_id, resolved_pid),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Reminder not found.")
        medicine = sanitize_text(payload.medicine, 120) if payload.medicine is not None else existing["medicine"]
        time_hhmm = payload.time.strip() if payload.time is not None else existing["time_hhmm"]
        if not _HHMM_RE.match(time_hhmm):
            raise HTTPException(status_code=400, detail="Time must be in HH:MM format.")
        instruction = sanitize_text(payload.instruction, 80) if payload.instruction is not None else existing["instruction"]
        enabled = (1 if payload.enabled else 0) if payload.enabled is not None else existing["enabled"]
        conn.execute(
            "UPDATE smartwatch_reminders SET medicine = ?, time_hhmm = ?, instruction = ?, enabled = ? WHERE id = ? AND patient_id = ?",
            (medicine, time_hhmm, instruction, enabled, reminder_id, resolved_pid),
        )
        reminders = [
            _serialize_reminder(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_reminders WHERE patient_id = ? ORDER BY time_hhmm ASC, created_at DESC",
                (resolved_pid,),
            ).fetchall()
        ]
    return {"reminders": reminders}


@router.delete("/reminders/{reminder_id}")
def delete_smartwatch_reminder(
    reminder_id: str,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        conn.execute(
            "DELETE FROM smartwatch_reminders WHERE id = ? AND patient_id = ?",
            (reminder_id, resolved_pid),
        )
        reminders = [
            _serialize_reminder(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_reminders WHERE patient_id = ? ORDER BY time_hhmm ASC, created_at DESC",
                (resolved_pid,),
            ).fetchall()
        ]
    return {"reminders": reminders}


@router.post("/medication-logs")
def create_smartwatch_med_log(
    payload: SmartwatchMedLogIn,
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    log_id = f"med-{secrets.token_hex(6)}"
    ts = now_iso()

    with sqlite_db.connect() as conn:
        conn.execute(
            """
            INSERT INTO smartwatch_medication_logs (
                id, patient_id, reminder_id, sent_at, confirmed_at,
                medicine, instruction, method, status
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                log_id,
                resolved_pid,
                sanitize_text(payload.reminder_id, 80),
                sanitize_text(payload.sent_at, 40) or ts,
                sanitize_text(payload.confirmed_at, 40) or ts,
                sanitize_text(payload.medicine, 120),
                sanitize_text(payload.instruction, 80),
                sanitize_text(payload.method, 60),
                sanitize_text(payload.status, 30),
            ),
        )
        med_logs = [
            _serialize_med_log(r)
            for r in conn.execute(
                "SELECT * FROM smartwatch_medication_logs WHERE patient_id = ? ORDER BY confirmed_at DESC LIMIT 50",
                (resolved_pid,),
            ).fetchall()
        ]
    return {"medLog": med_logs}


@router.delete("/medication-logs")
def clear_smartwatch_med_logs(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> Dict[str, Any]:
    resolved_pid = _resolve_pid(user, patient_id)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        cur = conn.execute("DELETE FROM smartwatch_medication_logs WHERE patient_id = ?", (resolved_pid,))
    return {"ok": True, "deleted": cur.rowcount, "medLog": []}
