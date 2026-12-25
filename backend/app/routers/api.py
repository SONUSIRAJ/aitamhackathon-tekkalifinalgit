from datetime import date
import json
import logging
import re
import secrets
from pathlib import Path
from typing import Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from app.ai import AIProviderError, ai_manager
from app.ai.prompts import get_instruction_modules, instruction_assembler, personality_store
from app.ai.prompts.config_store import PersonalityUpdateRequest
from app.config import settings
from app.contracts.automation import AutomationEvent, StubAutomationDispatcher
from app.db.sqlite_db import UPLOAD_DIR, now_iso, sqlite_db
from app.models.schemas import (
    AssistantQuery,
    FollowUpCreate,
    LoginRequest,
    ObservationDecision,
    PatientProfileUpdate,
    PrescriptionCreate,
    PrescriptionUpdate,
    RagAskQuery,
    RegisterRequest,
    RppgLogCreate,
    SymptomEntryCreate,
)
from app.services.assistant_adapter import assistant_adapter, is_casual_greeting, is_project_info_query
from app.services.assistant_actions import (
    build_health_summary,
    handle_pending_action_reply,
    plan_action_from_message,
    plan_turn_from_message,
)
from app.services.feature_status import CLINICAL_LIMITATIONS, FEATURE_STATUS_INVENTORY, PROJECT_IDENTITY, PROVENANCE_TAGS
from app.services.document_processor import (
    classify_document_category,
    classify_image_with_local_vision,
    process_document_bytes,
    validate_upload,
)
from app.services.memory import append_message, create_conversation, get_conversation_messages, list_memories
from app.services.pdf_report import generate_patient_summary_pdf
from app.services.rag import (
    build_patient_document_index_text,
    build_symptom_rag_query,
    classify_query_intent,
    extract_document_text,
    get_rag_status,
    medical_knowledge_rag,
    merge_rag_chunks,
    rag_service,
    reindex_patient_document_from_db,
    sync_rag_with_sqlite,
)
from app.services.security import (
    SESSION_COOKIE_NAME,
    check_patient_access,
    create_session_record,
    enforce_rate_limit,
    get_current_user,
    get_media_user,
    hash_password,
    log_activity,
    log_audit,
    require_admin,
    require_authenticated_session,
    require_clinician,
    resolve_patient_id_for_user,
    revoke_session_by_id,
    sanitize_text,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["sub-rosa"])
logger = logging.getLogger(__name__)
automation_stub = StubAutomationDispatcher()
DEFAULT_PATIENT_ID = "PT-SR-0042"


def _load_workspace_payload(patient_id: str, role: str) -> dict:
    with sqlite_db.connect() as conn:
        p = conn.execute("SELECT * FROM patient_profiles WHERE patient_id=?", (patient_id,)).fetchone()
        cnt = conn.execute("SELECT * FROM patient_contacts WHERE patient_id=?", (patient_id,)).fetchone()
        ec = conn.execute("SELECT * FROM emergency_contacts WHERE patient_id=? AND archived=0 ORDER BY priority_order ASC LIMIT 1", (patient_id,)).fetchone()
        alg_rows = conn.execute("SELECT allergen FROM allergies WHERE patient_id=? AND status='Active'", (patient_id,)).fetchall()
        cnd_rows = conn.execute("SELECT condition_name FROM conditions WHERE patient_id=? AND clinical_status IN ('Active','Chronic')", (patient_id,)).fetchall()

        docs = []
        doc_rows = conn.execute(
            """
            SELECT d.*, e.ocr_engine, e.extracted_text, e.summary, e.missing_info_note, e.extracted_fields_json
            FROM medical_documents d
            LEFT JOIN document_extractions e ON e.document_id = d.id
            WHERE d.patient_id = ? AND d.processing_status != 'archived'
            ORDER BY d.uploaded_at DESC
            """,
            (patient_id,),
        ).fetchall()
        for r in doc_rows:
            try:
                fields = json.loads(r["extracted_fields_json"] or "[]")
            except Exception:
                fields = []
            docs.append(
                {
                    "id": r["id"],
                    "name": r["file_name"],
                    "category": r["category"],
                    "mimeType": r["mime_type"] or "",
                    "sizeBytes": r["size_bytes"],
                    "uploadedAt": r["uploaded_at"],
                    "status": r["processing_status"],
                    "provenance": r["provenance"],
                    "ocr_engine": r["ocr_engine"],
                    "extracted_text": r["extracted_text"] or "",
                    "summary": r["summary"] or "",
                    "missingNote": r["missing_info_note"] or "",
                    "extractedFields": fields,
                    "storedPath": r["storage_object_path"],
                }
            )

        symptoms = [
            {
                "id": r["id"],
                "date": r["recorded_date"],
                "title": r["title"],
                "duration": r["duration"],
                "severity": r["severity"],
                "notes": r["notes"],
                "provenance": r["provenance"],
            }
            for r in conn.execute("SELECT * FROM symptoms_entries WHERE patient_id=? ORDER BY recorded_date DESC", (patient_id,)).fetchall()
        ]

        prescriptions = [
            {
                "id": r["id"],
                "medication": r["medication"],
                "dosage": r["dosage"],
                "frequency": r["frequency"],
                "duration": r["duration"],
                "schedule": {
                    "morning": bool(r["morning"]),
                    "afternoon": bool(r["afternoon"]),
                    "night": bool(r["night"]),
                    "prn": bool(r["prn"]),
                },
                "instruction": r["instruction"],
                "verified": bool(r["verified_by_clinician"]),
                "provenance": r["provenance"],
            }
            for r in conn.execute("SELECT * FROM prescriptions WHERE patient_id=? ORDER BY updated_at DESC", (patient_id,)).fetchall()
        ]

        observations = [
            {
                "id": r["id"],
                "title": r["title"],
                "severity": r["severity"],
                "provenance": r["provenance"],
                "status": r["status"],
                "clinicianNote": r["clinician_note"],
                "summary": r["summary"],
                "uncertainty": r["uncertainty"],
                "referenceTitle": r["reference_title"],
                "referenceExcerpt": r["reference_excerpt"],
                "sourceDocId": r["source_doc_id"],
            }
            for r in conn.execute("SELECT * FROM risk_observations WHERE patient_id=?", (patient_id,)).fetchall()
        ]

        followups = [
            {
                "id": r["id"],
                "type": r["item_type"],
                "text": r["text"],
                "due_date": r["due_date"],
                "provenance": r["provenance"],
                "approvedByClinician": bool(r["approved_by_clinician"]),
                "completed": bool(r["completed"]),
            }
            for r in conn.execute("SELECT * FROM follow_ups WHERE patient_id=?", (patient_id,)).fetchall()
        ]

        rppg = [
            {
                "id": r["id"],
                "timestamp": r["measured_at"][:16].replace("T", " "),
                "bpm": r["pulse_bpm"],
                "sqi": r["signal_quality"] or r["confidence_level"],
                "mode": "Validated Device"
                if r["device_source"] == "validated_device"
                else (r["confidence_level"] or "Contactless rPPG Estimate"),
                "device_source": r["device_source"],
                "referenceBpm": None,
            }
            for r in conn.execute("SELECT * FROM vital_measurements WHERE patient_id=? AND pulse_bpm IS NOT NULL ORDER BY measured_at DESC", (patient_id,)).fetchall()
        ]

        notifs = [
            {
                "id": r["id"],
                "title": r["title"],
                "body": r["body"],
                "time": r["created_at"][:10],
                "category": r["category"],
                "read": bool(r["read"]),
                "targetRoute": r["target_route"],
            }
            for r in conn.execute("SELECT * FROM notifications WHERE patient_id=? ORDER BY created_at DESC", (patient_id,)).fetchall()
        ]

        reviews = []
        if role in ("clinician", "admin"):
            reviews = [
                {
                    "id": r["id"],
                    "timestamp": r["created_at"][:16].replace("T", " "),
                    "actor": r["actor_name"],
                    "action": r["summary"],
                    "provenance": r["provenance"],
                }
                for r in conn.execute(
                    "SELECT * FROM activity_events WHERE patient_id=? AND actor_role='clinician' ORDER BY created_at DESC",
                    (patient_id,),
                ).fetchall()
            ]

        appointments = [
            {"id": r["id"], "title": r["title"], "scheduled_at": r["scheduled_at"], "status": r["status"]}
            for r in conn.execute(
                "SELECT id, title, scheduled_at, status FROM appointments WHERE patient_id=? ORDER BY scheduled_at ASC LIMIT 8",
                (patient_id,),
            ).fetchall()
        ]
        medicine_schedules = [
            {"id": r["id"], "medicine_name": r["medicine_name"], "prescribed_dose": r["prescribed_dose"], "reminder_times_json": r["reminder_times_json"]}
            for r in conn.execute(
                "SELECT id, medicine_name, prescribed_dose, reminder_times_json FROM medicine_schedules WHERE patient_id=? AND active=1 LIMIT 10",
                (patient_id,),
            ).fetchall()
        ]
        glucose_readings = [
            {"display_value": r["display_value"], "unit": r["unit"], "context": r["context"], "measured_at": r["measured_at"]}
            for r in conn.execute(
                "SELECT display_value, unit, context, measured_at FROM glucose_readings WHERE patient_id=? ORDER BY measured_at DESC LIMIT 5",
                (patient_id,),
            ).fetchall()
        ]
        wound_cases = [
            {"id": r["id"], "title": r["title"], "body_location": r["body_location"], "status": r["status"]}
            for r in conn.execute(
                "SELECT id, title, body_location, status FROM wound_cases WHERE patient_id=? ORDER BY updated_at DESC LIMIT 5",
                (patient_id,),
            ).fetchall()
        ]
        try:
            smartwatch_sessions = [
                {
                    "id": r["id"],
                    "recorded_at": r["recorded_at"],
                    "mode": r["mode"],
                    "avg_bpm": r["avg_bpm"],
                    "min_bpm": r["min_bpm"],
                    "max_bpm": r["max_bpm"],
                    "spo2_pct": r["spo2_pct"],
                    "status": r["status"],
                    "signal_quality": r["signal_quality"],
                }
                for r in conn.execute(
                    "SELECT id, recorded_at, mode, avg_bpm, min_bpm, max_bpm, spo2_pct, status, signal_quality "
                    "FROM smartwatch_sessions WHERE patient_id=? ORDER BY recorded_at DESC LIMIT 3",
                    (patient_id,),
                ).fetchall()
            ]
        except Exception:
            smartwatch_sessions = []

    patient_summary = {
        "id": p["patient_id"] if p else patient_id,
        "fullName": p["full_name"] if p else "",
        "dateOfBirth": p["date_of_birth"] if p else "",
        "age": p["age"] if p else None,
        "sex": p["sex_at_birth"] if p else "",
        "bloodGroup": p["blood_group"] if p else "",
        "phone": cnt["primary_phone"] if cnt else "",
        "email": cnt["email"] if cnt else "",
        "preferredLanguage": p["primary_language"] if p else "English",
        "emergencyContact": f"{ec['contact_name']} ({ec['relationship']}) — {ec['primary_phone']}" if ec else "",
        "allergies": ", ".join(r["allergen"] for r in alg_rows) or "None recorded",
        "chronicConditions": ", ".join(r["condition_name"] for r in cnd_rows) or "None recorded",
        "lastUpdated": (p["updated_at"][:10] if p else ""),
    }

    return {
        "role": role,
        "patient": patient_summary,
        "documents": docs,
        "symptomsAndHistory": symptoms,
        "prescriptions": prescriptions,
        "riskObservations": observations,
        "suggestedFollowUps": followups,
        "rppgMeasurements": rppg,
        "smartwatchSessions": smartwatch_sessions,
        "notifications": notifs,
        "reviewHistory": reviews,
        "appointments": appointments,
        "medicineSchedules": medicine_schedules,
        "glucoseReadings": glucose_readings,
        "woundCases": wound_cases,
        "ragBoundary": {"status": "qdrant_local_ready", "xai_voice_configured": bool(settings.xai_api_key)},
    }


@router.get("/health")
def health_check() -> dict:
    local_ai = ai_manager.health_status()
    rag_details = get_rag_status()
    return {
        "status": "ok",
        "service": "sub-rosa-api",
        "database": "sqlite_relational",
        "rag_status": "qdrant_local_ready",
        "rag_details": rag_details,
        "grok_voice_configured": bool(settings.cloud_ai_enabled and settings.xai_api_key),
        "automation_status": "stub_only",
        "local_ai": local_ai,
    }


@router.get("/system/features")
def get_system_features() -> dict:
    """Centralized, verified feature status & clinical safety inventory."""
    return {
        "project": PROJECT_IDENTITY,
        "features": FEATURE_STATUS_INVENTORY,
        "clinical_limitations": CLINICAL_LIMITATIONS,
        "provenance_tags": PROVENANCE_TAGS,
    }


@router.get("/ai/status")
def get_local_ai_status(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    """Safe localhost AI status & telemetry view (never exposes Ollama admin endpoints)."""
    return {
        "user_role": user.get("role", ""),
        **ai_manager.health_status(),
    }


@router.post("/ai/cancel/{request_id}")
def cancel_ai_generation(request_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    cancelled = ai_manager.cancel_request(request_id)
    log_audit(user["sub"], user["role"], "cancel_ai_generation", "ai_request", request_id, None, "allowed" if cancelled else "not_found")
    return {"request_id": request_id, "cancelled": cancelled}


@router.get("/ai/personality")
def get_ai_personality(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    cfg = personality_store.load()
    modules = [
        {
            "id": m.id,
            "order": m.order,
            "title": m.title,
            "purpose": m.purpose,
            "protected": m.protected,
        }
        for m in get_instruction_modules()
    ]
    return {
        "config": cfg.model_dump(),
        "modules": modules,
        "can_edit": user.get("role") == "admin",
        "protected_note": "Medical safety, RAG untrusted-data rules, privacy, and emergency instructions cannot be disabled.",
    }


@router.put("/ai/personality")
def update_ai_personality(payload: PersonalityUpdateRequest, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    require_admin(user)
    updated = personality_store.update(payload, actor_email=user.get("email", user["sub"]))
    log_audit(user["sub"], user["role"], "update_ai_personality", "ai_personality_config", "aditya", None, "allowed")
    return {"config": updated.model_dump()}


@router.get("/ai/instructions/preview")
def preview_ai_instructions(language: str = "en", voice_mode: bool = False, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    require_admin(user)
    assembled = instruction_assembler.assemble(language=language, voice_mode=voice_mode)
    return {
        "module_order": assembled.module_order,
        "protected_modules": assembled.protected_modules,
        "active_language": assembled.active_language,
        "system_prompt": assembled.system_prompt,
        "char_count": len(assembled.system_prompt),
    }


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _calculate_age_from_dob(dob_str: str) -> Optional[int]:
    if not dob_str:
        return None
    try:
        dob = date.fromisoformat(dob_str)
    except ValueError:
        raise HTTPException(status_code=400, detail="Date of birth must be in YYYY-MM-DD format.")
    today = date.today()
    if dob > today:
        raise HTTPException(status_code=400, detail="Date of birth cannot be in the future.")
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if years < 0 or years > 125:
        raise HTTPException(status_code=400, detail="Age must be between 0 and 125.")
    return years


def _build_auth_user_payload(user_row) -> dict:
    patient_id: Optional[str] = None
    dob = ""
    age: Optional[int] = None
    sex_at_birth = ""
    if user_row["role"] == "patient":
        with sqlite_db.connect() as conn:
            p = conn.execute(
                "SELECT patient_id, date_of_birth, age, sex_at_birth FROM patient_profiles WHERE user_id = ? LIMIT 1",
                (user_row["id"],),
            ).fetchone()
            if p:
                patient_id = p["patient_id"]
                dob = p["date_of_birth"] or ""
                age = p["age"]
                sex_at_birth = p["sex_at_birth"] or ""
    return {
        "id": user_row["id"],
        "full_name": user_row["full_name"],
        "email": user_row["email"],
        "role": user_row["role"],
        "patient_id": patient_id,
        "date_of_birth": dob,
        "age": age,
        "sex_at_birth": sex_at_birth,
    }


@router.post("/auth/register")
def register_user(req: RegisterRequest, request: Request, response: Response) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    if not req.consent_acknowledged:
        raise HTTPException(status_code=400, detail="Please acknowledge the terms and non-diagnostic notice to create your account.")
    email = sanitize_text(req.email, 160).lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    full_name = sanitize_text(req.full_name, 120)
    if len(full_name) < 2:
        raise HTTPException(status_code=400, detail="Please enter your full name.")
    dob = sanitize_text(req.date_of_birth, 20)
    computed_age = _calculate_age_from_dob(dob) if dob else None
    age = req.age if req.age is not None else computed_age
    if req.role == "patient" and not dob and age is None:
        raise HTTPException(status_code=400, detail="Please provide your date of birth or age.")
    sex_at_birth = req.sex_at_birth or "Prefer not to say"
    ts = now_iso()
    pt_id: Optional[str] = None

    with sqlite_db.connect() as conn:
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="An account with this email is already registered.")
        user_id = f"USR-{secrets.token_hex(5)}"
        conn.execute(
            "INSERT INTO users VALUES (?,?,?,?,?,0,'none','active',?,?)",
            (user_id, email, hash_password(req.password), req.role, full_name, ts, ts),
        )
        conn.execute(
            "INSERT INTO user_preferences VALUES (?,?,?,?,?,?,?,?,?,?)",
            (user_id, "en", "in_app", 0, 0, "standard", 1, 1, 1, ts),
        )
        if req.role == "patient":
            pt_id = f"PT-{secrets.token_hex(4).upper()}"
            preferred_name = full_name.split()[0] if full_name.split() else full_name
            conn.execute(
                """INSERT INTO patient_profiles (
                    patient_id, user_id, full_name, preferred_name, date_of_birth,
                    age, sex_at_birth, gender_identity, blood_group, marital_status,
                    nationality, primary_language, profile_status, verification_status,
                    registered_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pt_id, user_id, full_name, preferred_name, dob, age, sex_at_birth, "", "", "", "Indian", "English", "active", "unverified", ts, ts),
            )
            conn.execute(
                "INSERT INTO patient_contacts VALUES (?,?,?,?,?,?,?)",
                (f"cnt-{secrets.token_hex(4)}", pt_id, "", "", email, "In-App", ts),
            )
            conn.execute(
                "INSERT INTO medical_histories VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"mh-{secrets.token_hex(4)}", pt_id, "", "Standard medical care", "Not specified", "Independent", "", "patient_provided", 0, ts),
            )
            conn.execute(
                "INSERT INTO lifestyle_records VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"life-{secrets.token_hex(4)}", pt_id, "Never", "None", "Moderate", "Balanced", 7.0, "", "", ts),
            )
            conn.execute(
                "INSERT INTO consent_records VALUES (?,?,?,?,?,?,?,?)",
                (f"con-{secrets.token_hex(4)}", pt_id, "India DPDP Act 2023 Explicit Consent", "Core healthcare profile storage.", 1, "India DPDP Act 2023", "", ts),
            )
        elif req.role == "clinician":
            conn.execute(
                "INSERT INTO clinician_profiles VALUES (?,?,?,?,?,?,?)",
                (f"CLN-{secrets.token_hex(4).upper()}", user_id, full_name, "General Medicine", "", "Partner Clinic", email),
            )
        elif req.role == "caregiver":
            conn.execute(
                "INSERT INTO caregiver_profiles VALUES (?,?,?,?,?,?)",
                (f"CG-{secrets.token_hex(4).upper()}", user_id, full_name, "Family", "", email),
            )

    sess = create_session_record(user_id, req.role, email, "Registration Web Session")
    log_audit(user_id, req.role, "register", "users", user_id, pt_id, "allowed")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sess["token"],
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=86400,
        path="/",
    )
    return {
        "access_token": sess["token"],
        "patient_id": pt_id,
        "user": {
            "id": user_id,
            "full_name": full_name,
            "email": email,
            "role": req.role,
            "patient_id": pt_id,
            "date_of_birth": dob,
            "age": age,
            "sex_at_birth": sex_at_birth,
        },
    }


@router.post("/auth/login")
def login_user(req: LoginRequest, request: Request, response: Response) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    email = sanitize_text(req.email, 160).lower()
    with sqlite_db.connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or not verify_password(req.password, user["password_hash"]):
        log_audit(email, "anonymous", "login_failed", "users", email, None, "denied")
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if user["account_status"] != "active":
        raise HTTPException(status_code=403, detail="This account is not active.")
    if req.role and user["role"] != req.role:
        raise HTTPException(status_code=403, detail=f"Account is not registered for role '{req.role}'.")

    user_payload = _build_auth_user_payload(user)
    sess = create_session_record(user["id"], user["role"], email, "Web Browser Login")
    log_audit(user["id"], user["role"], "login", "users", user["id"], user_payload["patient_id"], "allowed")
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sess["token"],
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=86400,
        path="/",
    )
    return {
        "access_token": sess["token"],
        "patient_id": user_payload["patient_id"],
        "user": user_payload,
    }


@router.get("/auth/me")
def get_authenticated_user(claims: Dict[str, str] = Depends(require_authenticated_session)) -> dict:
    with sqlite_db.connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (claims.get("sub", ""),)).fetchone()
    if not user or user["account_status"] != "active":
        raise HTTPException(status_code=401, detail="User account no longer exists or is inactive.")
    user_payload = _build_auth_user_payload(user)
    return {
        "user": user_payload,
        "patient_id": user_payload["patient_id"],
        "session_id": claims.get("sid"),
    }


@router.post("/auth/logout")
def logout_user(response: Response, claims: Dict[str, str] = Depends(require_authenticated_session)) -> dict:
    revoked = revoke_session_by_id(claims.get("sid"))
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    log_audit(claims.get("sub", ""), claims.get("role", ""), "logout", "authentication_sessions", claims.get("sid", ""), None, "allowed")
    return {"ok": True, "revoked": revoked}


@router.get("/workspace")
def get_workspace(patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    return _load_workspace_payload(resolved_pid, user["role"])


@router.put("/patient/profile")
def update_profile(payload: PatientProfileUpdate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        conn.execute(
            "UPDATE patient_profiles SET full_name=?, age=?, sex_at_birth=?, blood_group=?, primary_language=?, updated_at=? WHERE patient_id=?",
            (sanitize_text(payload.fullName, 120), payload.age, payload.sex, sanitize_text(payload.bloodGroup, 12), sanitize_text(payload.preferredLanguage, 32), ts, resolved_pid),
        )
        conn.execute(
            "UPDATE patient_contacts SET primary_phone=?, updated_at=? WHERE patient_id=?",
            (sanitize_text(payload.phone, 32), ts, resolved_pid),
        )
    log_activity(resolved_pid, user["email"], user["role"], "Patient Profile", "Updated quick profile fields.")
    return {"patient": _load_workspace_payload(resolved_pid, user["role"])["patient"]}


@router.post("/symptoms")
def add_symptom(payload: SymptomEntryCreate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    sym_id = f"sym-{secrets.token_hex(5)}"
    today = now_iso()[:10]
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO symptoms_entries VALUES (?,?,?,?,?,?,?,?,?)",
            (sym_id, resolved_pid, today, sanitize_text(payload.title, 200), sanitize_text(payload.duration, 80), sanitize_text(payload.severity, 60), sanitize_text(payload.notes, 1000), "patient_provided", "Active"),
        )
    log_activity(resolved_pid, user["email"], user["role"], "Symptoms & History", f"Added symptom: {payload.title}.")
    return {"entry": {"id": sym_id, "date": today, **payload.model_dump(), "provenance": "patient_provided"}}


def _create_wound_record_from_image(
    patient_id: str,
    user: Dict[str, str],
    filename: str,
    data: bytes,
    vision_meta: Optional[Dict[str, str]] = None,
    ts: Optional[str] = None,
) -> Dict[str, str]:
    """Create a Wound Progress case + initial photo entry from an auto-classified injury image."""
    from app.routers.medical_records_api import WOUND_PHOTO_DIR, _inspect_wound_image

    now_ts = ts or now_iso()
    wound_id = f"wnd-{secrets.token_hex(4)}"
    ext = Path(filename or "wound.jpg").suffix.lower() or ".jpg"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".jpg"
    fname = f"{wound_id}_{secrets.token_hex(5)}{ext}"
    WOUND_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    (WOUND_PHOTO_DIR / fname).write_bytes(data)

    meta = vision_meta or {}
    title = sanitize_text(meta.get("title") or "Uploaded Wound Photo", 140)
    body_loc = sanitize_text(meta.get("body_location") or "Unspecified area", 100)
    obs = sanitize_text(meta.get("visual_observation") or "", 300)
    pixel_summary = _inspect_wound_image(data)
    visual_summary = (
        f"{obs} (Informational visual observation only, not a diagnosis.) | {pixel_summary}"
        if obs
        else pixel_summary
    )
    notes = sanitize_text(obs or "Auto-sorted wound photograph — add follow-up photos to track changes.", 400)
    photo_url = f"/api/records/wounds/photo/{fname}"

    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO wound_cases VALUES (?,?,?,?,?,?,?,?,?,?)",
            (wound_id, patient_id, title, body_loc, now_ts[:10], "Auto-sorted uploaded photo", notes, "Active", now_ts, now_ts),
        )
        conn.execute(
            "INSERT INTO wound_entries VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                f"went-{secrets.token_hex(5)}",
                wound_id,
                patient_id,
                photo_url,
                now_ts,
                notes,
                None,
                "Initial baseline",
                "",
                visual_summary,
                now_ts,
            ),
        )
    log_audit(user["sub"], user["role"], "create_wound_case_auto", "wound_cases", wound_id, patient_id, "allowed")
    log_activity(patient_id, user["email"], user["role"], "Wound Progress", f"Auto-sorted {filename} into Wound Progress ({title}).", "patient_provided")
    return {"wound_id": wound_id, "title": title, "body_location": body_loc, "photo_url": photo_url, "visual_summary": visual_summary}


async def _route_classified_document(
    doc_id: str,
    patient_id: str,
    dest: Path,
    content_type: str,
    resolved_category: str,
    user: Dict[str, str],
) -> Dict[str, object]:
    """Run specialized Prescription or Lab Report extraction pipelines automatically when applicable."""
    routed_to = "medical_documents"
    linked_scan_id = None
    extracted_items_count = 0

    if resolved_category == "Prescription":
        routed_to = "prescriptions"
        try:
            from app.services.prescription_scanner.pipeline import run_scan_pipeline

            scan_res = await run_scan_pipeline(
                image_path=str(dest),
                patient_id=patient_id,
                document_id=doc_id,
                actor_user_id=user["sub"],
            )
            linked_scan_id = scan_res.get("scan_id")
            extracted_items_count = len(scan_res.get("items") or [])
        except Exception as exc:
            logger.warning("prescription_auto_route_failed doc_id=%s err=%s", doc_id, exc)
    elif resolved_category == "Lab Report":
        routed_to = "lab_reports"
        try:
            from app.services.lab_report_scanner.lab_pipeline import run_lab_pipeline

            lab_res = await run_lab_pipeline(
                file_path=str(dest),
                mime_type=content_type or "application/octet-stream",
                patient_id=patient_id,
                actor_user_id=user["sub"],
                document_id=doc_id,
            )
            linked_scan_id = lab_res.get("scan_id") or lab_res.get("id")
            extracted_items_count = len(lab_res.get("results") or [])
        except Exception as exc:
            logger.warning("lab_auto_route_failed doc_id=%s err=%s", doc_id, exc)
    elif resolved_category == "Medicine Photo":
        routed_to = "medicines"
    elif resolved_category == "Medical History":
        routed_to = "medical_history"

    return {
        "routed_to": routed_to,
        "scan_id": linked_scan_id,
        "extracted_items_count": extracted_items_count,
    }


@router.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    category: str = Form(default="Auto-Detect"),
    patient_id: Optional[str] = Form(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="upload")
    data = await file.read()
    valid, reason = validate_upload(file.filename or "", file.content_type or "", data)
    if not valid:
        raise HTTPException(status_code=400, detail=reason)

    doc_id = f"doc-{secrets.token_hex(5)}"
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "upload.bin").name)[:100]
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = UPLOAD_DIR / f"{doc_id}_{safe_name}"
    dest.write_bytes(data)

    processed = process_document_bytes(file.filename or "upload.bin", file.content_type or "", data)
    raw_cat = (category or "").strip()
    auto_reason = ""
    vision_meta: Optional[Dict[str, str]] = None
    is_image = str(file.content_type or "").lower().startswith("image/") or Path(safe_name).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    should_auto = raw_cat.lower() in {"", "auto", "auto-detect", "auto detect", "medical document"}
    if should_auto:
        resolved_cat, auto_reason = classify_document_category(
            str(processed.get("extracted_text") or ""),
            file.filename or safe_name,
        )
        # For images with sparse/no OCR text or ambiguous fallback, run local Ollama Vision classifier (no API key needed)
        if is_image and (resolved_cat == "Medical Document" or len(str(processed.get("extracted_text") or "").strip()) < 45):
            vision_meta = classify_image_with_local_vision(
                data,
                str(processed.get("extracted_text") or ""),
                file.filename or safe_name,
            )
            if vision_meta and vision_meta.get("category"):
                resolved_cat = vision_meta["category"]
                auto_reason = "Detected visually via local AI image classifier"
    else:
        resolved_cat = sanitize_text(raw_cat, 60)

    ts = now_iso()

    # Route wound/skin-injury photos directly into Wound Progress tracking (no duplicate Medical Document row)
    if resolved_cat == "Wound Progress":
        dest.unlink(missing_ok=True)
        wound_info = _create_wound_record_from_image(
            patient_id=resolved_pid,
            user=user,
            filename=file.filename or safe_name,
            data=data,
            vision_meta=vision_meta,
            ts=ts,
        )
        return {
            "document": {
                "id": wound_info["wound_id"],
                "name": wound_info["title"],
                "category": "Wound Progress",
                "detected_category": "Wound Progress",
                "routed_to": "wound_progress",
                "wound_id": wound_info["wound_id"],
                "scan_id": None,
                "extracted_items_count": 1,
                "sizeBytes": len(data),
                "uploadedAt": ts[:10],
                "provenance": "patient_provided",
                "photo_url": wound_info["photo_url"],
                "summary": wound_info["visual_summary"],
            },
            "wound": wound_info,
        }

    fields = list(processed.get("extractedFields") or [])
    if auto_reason:
        fields.append({"key": "Detected Type", "value": resolved_cat, "flag": "Auto-Sorted"})
    summary_text = str(processed.get("summary") or "")
    if resolved_cat != raw_cat and auto_reason:
        summary_text = f"Auto-sorted as {resolved_cat}. {summary_text}".strip()

    # Persist medical_documents row FIRST so child scan tables' foreign key (document_id) always succeeds
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO medical_documents VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (doc_id, resolved_pid, file.filename, resolved_cat, str(dest), file.content_type or "application/octet-stream", len(data), processed["status"], 1, "extracted", ts[:10]),
        )
        conn.execute(
            "INSERT INTO document_extractions VALUES (?,?,?,?,?,?,?,?,?,?)",
            (f"ext-{secrets.token_hex(5)}", doc_id, resolved_pid, processed["ocr_engine"], processed["extracted_text"], summary_text, processed["missingNote"], json.dumps(fields), 0, ts),
        )

    # Run specialized Prescription / Lab extraction pipelines automatically
    route_info = await _route_classified_document(
        doc_id=doc_id,
        patient_id=resolved_pid,
        dest=dest,
        content_type=file.content_type or "application/octet-stream",
        resolved_category=resolved_cat,
        user=user,
    )

    if route_info["extracted_items_count"]:
        summary_text = f"{summary_text} ({route_info['extracted_items_count']} item(s) sent for review.)".strip()
        with sqlite_db.connect() as conn:
            conn.execute(
                "UPDATE document_extractions SET summary=? WHERE document_id=? AND patient_id=?",
                (summary_text, doc_id, resolved_pid),
            )

    index_text = build_patient_document_index_text(
        file.filename or safe_name,
        resolved_cat,
        str(processed.get("extracted_text") or ""),
        summary_text,
    )
    if index_text:
        rag_service.index_document(resolved_pid, doc_id, file.filename or safe_name, index_text)

    automation_stub.emit(
        AutomationEvent(
            event_type="document.uploaded",
            actor_id=user["sub"],
            patient_id=resolved_pid,
            consent_verified=True,
            clinician_approved=False,
            payload={"doc_id": doc_id, "category": resolved_cat, "scan_id": route_info["scan_id"]},
        )
    )
    log_activity(resolved_pid, user["email"], user["role"], "Medical Documents", f"Uploaded {file.filename} ({resolved_cat}).", "extracted")
    return {
        "document": {
            "id": doc_id,
            "name": file.filename,
            "category": resolved_cat,
            "detected_category": resolved_cat,
            "routed_to": route_info["routed_to"],
            "scan_id": route_info["scan_id"],
            "extracted_items_count": route_info["extracted_items_count"],
            "sizeBytes": len(data),
            "uploadedAt": ts[:10],
            "provenance": "extracted",
            "storedPath": str(dest),
            **processed,
            "summary": summary_text,
            "extractedFields": fields,
        }
    }


@router.post("/documents/{doc_id}/retry")
async def retry_document(doc_id: str, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="upload")
    with sqlite_db.connect() as conn:
        doc = conn.execute("SELECT * FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        raw_path = doc["storage_object_path"]
        raw_bytes = Path(raw_path).read_bytes() if raw_path and Path(raw_path).exists() else b""
        if raw_bytes:
            processed = process_document_bytes(doc["file_name"], doc["mime_type"] or "", raw_bytes)
        else:
            processed = {"status": "processed", "ocr_engine": "manual-ready", "extracted_text": "", "summary": "Marked ready for manual clinician visual verification.", "missingNote": "Verify physical document.", "extractedFields": []}

        resolved_cat = str(doc["category"] or "Medical Document")
        auto_reason = ""
        vision_meta: Optional[Dict[str, str]] = None
        is_image = str(doc["mime_type"] or "").lower().startswith("image/") or Path(str(doc["file_name"] or "")).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        if resolved_cat.lower() in {"", "auto", "auto-detect", "auto detect", "medical document"}:
            resolved_cat, auto_reason = classify_document_category(
                str(processed.get("extracted_text") or ""),
                str(doc["file_name"] or ""),
            )
            if raw_bytes and is_image and (resolved_cat == "Medical Document" or len(str(processed.get("extracted_text") or "").strip()) < 45):
                vision_meta = classify_image_with_local_vision(
                    raw_bytes,
                    str(processed.get("extracted_text") or ""),
                    str(doc["file_name"] or ""),
                )
                if vision_meta and vision_meta.get("category"):
                    resolved_cat = vision_meta["category"]
                    auto_reason = "Detected visually via local AI image classifier"

        if resolved_cat == "Wound Progress" and raw_bytes:
            conn.execute("DELETE FROM document_extractions WHERE document_id=? AND patient_id=?", (doc_id, resolved_pid))
            conn.execute("DELETE FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid))
            move_to_wound = True
        else:
            move_to_wound = False
            summary_text = str(processed.get("summary") or "")
            if auto_reason and resolved_cat != doc["category"]:
                summary_text = f"Auto-sorted as {resolved_cat}. {summary_text}".strip()

            conn.execute(
                "UPDATE medical_documents SET category=?, processing_status=? WHERE id=?",
                (resolved_cat, processed["status"], doc_id),
            )
            conn.execute(
                "UPDATE document_extractions SET ocr_engine=?, extracted_text=?, summary=?, missing_info_note=? WHERE document_id=?",
                (processed["ocr_engine"], processed["extracted_text"], summary_text, processed["missingNote"], doc_id),
            )

    if move_to_wound:
        if raw_path and Path(raw_path).exists():
            Path(raw_path).unlink(missing_ok=True)
        rag_service.delete_document_vectors(resolved_pid, doc_id)
        wound_info = _create_wound_record_from_image(
            patient_id=resolved_pid,
            user=user,
            filename=str(doc["file_name"] or "wound.jpg"),
            data=raw_bytes,
            vision_meta=vision_meta,
        )
        return {
            "document": {
                "id": wound_info["wound_id"],
                "name": wound_info["title"],
                "category": "Wound Progress",
                "detected_category": "Wound Progress",
                "routed_to": "wound_progress",
                "wound_id": wound_info["wound_id"],
                "scan_id": None,
                "extracted_items_count": 1,
                "photo_url": wound_info["photo_url"],
                "summary": wound_info["visual_summary"],
            },
            "wound": wound_info,
        }

    route_info = {"routed_to": "medical_documents", "scan_id": None, "extracted_items_count": 0}
    if raw_path and Path(raw_path).exists():
        route_info = await _route_classified_document(
            doc_id=doc_id,
            patient_id=resolved_pid,
            dest=Path(raw_path),
            content_type=str(doc["mime_type"] or "application/octet-stream"),
            resolved_category=resolved_cat,
            user=user,
        )
    if route_info["extracted_items_count"]:
        summary_text = f"{summary_text} ({route_info['extracted_items_count']} item(s) sent for review.)".strip()
        with sqlite_db.connect() as conn:
            conn.execute(
                "UPDATE document_extractions SET summary=? WHERE document_id=? AND patient_id=?",
                (summary_text, doc_id, resolved_pid),
            )
    reindex_patient_document_from_db(resolved_pid, doc_id)
    return {
        "document": {
            "id": doc_id,
            "name": doc["file_name"],
            "category": resolved_cat,
            "routed_to": route_info["routed_to"],
            "scan_id": route_info["scan_id"],
            "extracted_items_count": route_info["extracted_items_count"],
            **processed,
            "summary": summary_text,
        }
    }


@router.get("/documents/{doc_id}/file")
def download_original_document(doc_id: str, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_media_user)) -> Response:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    with sqlite_db.connect() as conn:
        doc = conn.execute("SELECT file_name, mime_type, storage_object_path FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid)).fetchone()
    if not doc or not doc["storage_object_path"] or not Path(doc["storage_object_path"]).exists():
        raise HTTPException(status_code=404, detail="Original document file not found.")
    return Response(content=Path(doc["storage_object_path"]).read_bytes(), media_type=doc["mime_type"] or "application/octet-stream")


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: str, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        doc = conn.execute("SELECT storage_object_path FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid)).fetchone()
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found.")
        if doc["storage_object_path"] and Path(doc["storage_object_path"]).exists():
            Path(doc["storage_object_path"]).unlink()
        conn.execute("DELETE FROM document_extractions WHERE document_id=? AND patient_id=?", (doc_id, resolved_pid))
        conn.execute("DELETE FROM medical_documents WHERE id=? AND patient_id=?", (doc_id, resolved_pid))
    rag_service.delete_document_vectors(resolved_pid, doc_id)
    log_audit(user["sub"], user["role"], "delete_document", "medical_documents", doc_id, resolved_pid, "allowed")
    return {"deleted": doc_id}


@router.post("/prescriptions")
def create_prescription(payload: PrescriptionCreate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    is_clin = user["role"] == "clinician"
    rx_id = f"rx-{secrets.token_hex(5)}"
    prov = "clinician_confirmed" if is_clin else "patient_provided"
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO prescriptions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rx_id, resolved_pid, payload.source_doc_id, sanitize_text(payload.medication, 160), sanitize_text(payload.dosage, 100), sanitize_text(payload.frequency, 100), sanitize_text(payload.duration, 80), int(payload.morning), int(payload.afternoon), int(payload.night), int(payload.prn), sanitize_text(payload.instruction, 400), int(is_clin), prov, now_iso()),
        )
    return {
        "prescription": {
            "id": rx_id,
            "medication": payload.medication,
            "dosage": payload.dosage,
            "frequency": payload.frequency,
            "duration": payload.duration,
            "schedule": {"morning": payload.morning, "afternoon": payload.afternoon, "night": payload.night, "prn": payload.prn},
            "instruction": payload.instruction,
            "verified": is_clin,
            "provenance": prov,
        }
    }


@router.patch("/prescriptions/{rx_id}")
def update_prescription(rx_id: str, payload: PrescriptionUpdate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    updates = payload.model_dump(exclude_none=True)
    if "verified" in updates:
        require_clinician(user)
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT * FROM prescriptions WHERE id=? AND patient_id=?", (rx_id, resolved_pid)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Prescription not found.")
        verified = int(updates.get("verified", row["verified_by_clinician"]))
        prov = "clinician_confirmed" if updates.get("verified") is True else ("extracted" if updates.get("verified") is False else row["provenance"])
        conn.execute(
            "UPDATE prescriptions SET medication=?, dosage=?, frequency=?, duration=?, instruction=?, verified_by_clinician=?, provenance=?, updated_at=? WHERE id=?",
            (
                updates.get("medication", row["medication"]),
                updates.get("dosage", row["dosage"]),
                updates.get("frequency", row["frequency"]),
                updates.get("duration", row["duration"]),
                updates.get("instruction", row["instruction"]),
                verified,
                prov,
                now_iso(),
                rx_id,
            ),
        )
        updated = dict(conn.execute("SELECT * FROM prescriptions WHERE id=?", (rx_id,)).fetchone())
    updated["verified"] = bool(updated["verified_by_clinician"])
    return {"prescription": updated}


@router.post("/clinical-review/observations/{obs_id}")
def review_observation(obs_id: str, decision: ObservationDecision, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    require_clinician(user)
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT * FROM risk_observations WHERE id=? AND patient_id=?", (obs_id, resolved_pid)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Observation not found.")
        prov = "clinician_confirmed" if decision.status == "confirmed" else row["provenance"]
        conn.execute(
            "UPDATE risk_observations SET status=?, clinician_note=?, provenance=? WHERE id=?",
            (decision.status, sanitize_text(decision.clinicianNote, 600), prov, obs_id),
        )
        updated = dict(conn.execute("SELECT * FROM risk_observations WHERE id=?", (obs_id,)).fetchone())
    log_activity(resolved_pid, user["email"], "clinician", "Early Risk Review", f"Marked observation {obs_id} as {decision.status}.", "clinician_confirmed")
    return {"observation": updated}


@router.post("/clinical-review/follow-ups")
def add_clinician_followup(payload: FollowUpCreate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    require_clinician(user)
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    fu_id = f"fu-{secrets.token_hex(5)}"
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO follow_ups VALUES (?,?,?,?,?,?,?,0)",
            (fu_id, resolved_pid, "Clinician Plan", sanitize_text(payload.text, 300), "", "clinician_confirmed", 1),
        )
    return {"followUp": {"id": fu_id, "type": "Clinician Plan", "text": payload.text.strip(), "provenance": "clinician_confirmed", "approvedByClinician": True}}


@router.get("/reports/summary.pdf")
def export_summary_pdf(patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_media_user)) -> Response:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    state = _load_workspace_payload(resolved_pid, user["role"])
    pdf_bytes = generate_patient_summary_pdf(state)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="Inochi_Summary_{resolved_pid}.pdf"'},
    )


def _resolve_assistant_patient_id(user: Dict[str, str], requested_patient_id: Optional[str]) -> str:
    return resolve_patient_id_for_user(user, requested_patient_id, DEFAULT_PATIENT_ID)


def _preview_reply_for_action(action: dict, language: str) -> str:
    atype = action.get("action_type")
    proposed = action.get("proposed") or {}
    if atype == "create_medicine_reminder":
        med = proposed.get("medicine_name", "medicine")
        amb = proposed.get("time_ambiguous")
        if amb:
            if language == "te":
                return f"{med} రిమైండర్ కోసం ప్రివ్యూ సిద్ధంగా ఉంది. ఇది 12:00 PM లేదా 12:00 AM కాదో దయచేసి నిర్ధారించండి:"
            if language == "hi":
                return f"{med} रिमाइंडर का पूर्वावलोकन तैयार है। कृपया पुष्टि करें कि यह 12:00 PM है या 12:00 AM:"
            return f"I can prepare a medicine reminder for {med}. Please confirm whether it is AM or PM, or review the details below:"
        if language == "te":
            return f"{med} రిమైండర్ ప్రివ్యూ సిద్ధంగా ఉంది. మార్పు యొక్క సారాంశం ఇక్కడ ఉంది:"
        if language == "hi":
            return f"मैं {med} का रिमाइंडर सेट करने के लिए तैयार कर सकता हूँ। यहाँ विवरण दिया गया है:"
        return f"I can prepare this reminder for {med}. Here is a summary of the change:"
    if atype == "update_profile_field":
        lbl = proposed.get("label") or proposed.get("field") or "profile"
        val = proposed.get("display") or proposed.get("value") or ""
        if language == "te":
            return f"మీ {lbl} ని {val} గా మార్చడానికి సిద్ధంగా ఉంది. మార్పు సారాంశం:"
        if language == "hi":
            return f"मैं आपकी {lbl} को {val} में अपडेट करने के लिए तैयार कर सकता हूँ। यहाँ सारांश है:"
        return f"I can update your {str(lbl).lower()} to {val}. Here is a summary of the change:"
    if language == "te":
        return "మీ అభ్యర్థన ప్రకారం మార్పు ప్రివ్యూ సిద్ధంగా ఉంది:"
    if language == "hi":
        return "मैंने आपके अनुरोध के अनुसार बदलाव तैयार किया है:"
    return "I understand. I have prepared this update for your review:"


def _ensure_conversation_with_title(user_id: str, patient_id: str, conv_id: Optional[str], first_message: str) -> str:
    if not conv_id:
        conv = create_conversation(user_id, patient_id, first_message[:48])
        return conv["id"]
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT title FROM conversations WHERE id=? AND user_id=?", (conv_id, user_id)).fetchone()
        if row and row["title"] in ("New Health Discussion", "New Health Conversation"):
            clean_title = sanitize_text(first_message, 60) or row["title"]
            conn.execute("UPDATE conversations SET title=? WHERE id=?", (clean_title, conv_id))
    return conv_id


def _execute_controlled_turn(
    payload: AssistantQuery,
    patient_id: str,
    user: Dict[str, str],
    conv_id: Optional[str],
    history: list,
) -> Optional[Dict[str, object]]:
    """Run strict confirmation handling, reminder choices, module lookups, and write proposals."""
    if getattr(settings, "chat_only_mode", False):
        return None

    # Step 1: Strictly scoped confirmation / cancellation against immediately preceding assistant prompt
    if conv_id:
        action_reply = handle_pending_action_reply(payload.message, patient_id, user, conv_id, language=payload.language)
        if action_reply is not None:
            act_meta: Dict[str, object] = {
                "action_outcome": action_reply["outcome"],
                "action_id": action_reply["action"]["id"],
            }
            if action_reply.get("meta_extra"):
                act_meta.update(action_reply["meta_extra"])
            if action_reply.get("client_effect"):
                act_meta["client_effect"] = action_reply["client_effect"]
            append_message(user["sub"], conv_id, "user", payload.message, payload.language, provenance="patient_provided")
            append_message(user["sub"], conv_id, "assistant", action_reply["reply"], payload.language, provenance="patient_provided", meta=act_meta)
            return {
                "reply": action_reply["reply"],
                "language": payload.language,
                "provenance": "patient_provided",
                "citations": [],
                "conversation_id": conv_id,
                "pending_action": action_reply["action"],
                "meta": act_meta,
            }

    # Step 2: Check reminder choices, module navigation, clarifications, and write proposals
    if not is_casual_greeting(payload.message) and not is_project_info_query(payload.message):
        active_cid = _ensure_conversation_with_title(user["sub"], patient_id, conv_id, payload.message)
        turn = plan_turn_from_message(
            payload.message,
            patient_id,
            user,
            conversation_id=active_cid,
            history=history,
            language=payload.language,
        )
        if turn is not None:
            if turn["kind"] == "pending_action":
                pa = turn["action"]
                append_message(user["sub"], active_cid, "user", payload.message, payload.language, provenance="patient_provided")
                append_message(
                    user["sub"],
                    active_cid,
                    "assistant",
                    turn["reply"],
                    payload.language,
                    provenance="ai_suggested",
                    pending_action_id=pa["id"],
                    meta=turn.get("meta") or {},
                )
                return {
                    "reply": turn["reply"],
                    "language": payload.language,
                    "provenance": "ai_suggested",
                    "citations": [],
                    "conversation_id": active_cid,
                    "pending_action": pa,
                    "meta": turn.get("meta") or {},
                }
            if turn["kind"] == "direct_reply":
                tmeta = turn.get("meta") or {}
                append_message(user["sub"], active_cid, "user", payload.message, payload.language, provenance="patient_provided")
                append_message(
                    user["sub"],
                    active_cid,
                    "assistant",
                    turn["reply"],
                    payload.language,
                    provenance=turn.get("provenance", "ai_suggested"),
                    citations=turn.get("citations") or [],
                    meta=tmeta,
                )
                return {
                    "reply": turn["reply"],
                    "language": payload.language,
                    "provenance": turn.get("provenance", "ai_suggested"),
                    "citations": turn.get("citations") or [],
                    "conversation_id": active_cid,
                    "pending_action": None,
                    "meta": tmeta,
                }
    return None


@router.post("/assistant/query")
def query_assistant(payload: AssistantQuery, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    patient_id = _resolve_assistant_patient_id(user, payload.patient_id)
    check_patient_access(user, patient_id, mode="read")

    conv_id = payload.conversation_id
    history = get_conversation_messages(user["sub"], conv_id) if conv_id else []
    if conv_id and history is None:
        raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")

    controlled = _execute_controlled_turn(payload, patient_id, user, conv_id, history)
    if controlled is not None:
        return controlled

    turn_intent = classify_query_intent(payload.message, history)
    if (
        getattr(settings, "chat_only_mode", False)
        or is_casual_greeting(payload.message)
        or is_project_info_query(payload.message)
        or turn_intent in ("greeting", "language_switch", "non_medical")
    ):
        state, rag_chunks, memories = {}, [], []
    else:
        # Pure terminology/drug/nutrition/ICD/ECG reference queries should not leak unrelated patient records.
        if turn_intent == "medical_info":
            state, memories, patient_chunks = {}, [], []
        else:
            state = _load_workspace_payload(patient_id, user["role"])
            memories = list_memories(user["sub"], patient_id)
            rag_query_pat = build_symptom_rag_query(payload.message, history)
            patient_chunks = rag_service.search_patient_knowledge(patient_id, rag_query_pat, limit=3)
        rag_query = build_symptom_rag_query(payload.message, history)
        knowledge_chunks = medical_knowledge_rag.search(rag_query, limit=5, approved_only=True)
        rag_chunks = merge_rag_chunks(patient_chunks, knowledge_chunks, max_patient=3, max_knowledge=3, min_score=0.45, query=rag_query)

    result = assistant_adapter.respond(payload.message, payload.language, state, rag_chunks, memories, history=history, model=payload.model)
    conv_id = _ensure_conversation_with_title(user["sub"], patient_id, conv_id, payload.message)

    resolved_lang = str(result.get("language") or payload.language)
    append_message(user["sub"], conv_id, "user", payload.message, resolved_lang, provenance="patient_provided")
    append_message(
        user["sub"],
        conv_id,
        "assistant",
        str(result["reply"]),
        resolved_lang,
        provenance=str(result["provenance"]),
        citations=list(result.get("citations", [])),
    )
    return {**result, "conversation_id": conv_id, "pending_action": None, "meta": {}}


@router.post("/assistant/stream")
def stream_assistant(payload: AssistantQuery, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> StreamingResponse:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    patient_id = _resolve_assistant_patient_id(user, payload.patient_id)
    check_patient_access(user, patient_id, mode="read")

    conv_id = payload.conversation_id
    history = get_conversation_messages(user["sub"], conv_id) if conv_id else []
    if conv_id and history is None:
        raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")
    conv_id = _ensure_conversation_with_title(user["sub"], patient_id, conv_id, payload.message)

    controlled = _execute_controlled_turn(payload, patient_id, user, conv_id, history)
    if controlled is not None:
        def controlled_stream():
            yield f"data: {json.dumps({'type': 'meta', 'conversation_id': controlled['conversation_id'], 'citations': controlled['citations'], 'pending_action': controlled['pending_action'], 'meta': controlled['meta']})}\n\n"
            yield f"data: {json.dumps({'type': 'delta', 'delta': controlled['reply']})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': controlled['conversation_id'], 'reply': controlled['reply'], 'citations': controlled['citations'], 'pending_action': controlled['pending_action'], 'meta': controlled['meta']})}\n\n"

        return StreamingResponse(controlled_stream(), media_type="text/event-stream")

    turn_intent = classify_query_intent(payload.message, history)
    if (
        getattr(settings, "chat_only_mode", False)
        or is_casual_greeting(payload.message)
        or is_project_info_query(payload.message)
        or turn_intent in ("greeting", "language_switch", "non_medical")
    ):
        state, rag_chunks, memories = {}, [], []
    else:
        if turn_intent == "medical_info":
            state, memories, patient_chunks = {}, [], []
        else:
            state = _load_workspace_payload(patient_id, user["role"])
            memories = list_memories(user["sub"], patient_id)
            rag_query_pat = build_symptom_rag_query(payload.message, history)
            patient_chunks = rag_service.search_patient_knowledge(patient_id, rag_query_pat, limit=3)
        rag_query = build_symptom_rag_query(payload.message, history)
        knowledge_chunks = medical_knowledge_rag.search(rag_query, limit=5, approved_only=True)
        rag_chunks = merge_rag_chunks(patient_chunks, knowledge_chunks, max_patient=3, max_knowledge=3, min_score=0.45, query=rag_query)

    req_obj, refusal, citations, stream_iter = assistant_adapter.stream_respond(
        payload.message, payload.language, state, rag_chunks, memories, history=history, model=payload.model
    )
    meta_info = getattr(req_obj, "_inochi_meta", {}) if req_obj is not None else {}
    resolved_lang = str(
        (refusal or {}).get("language")
        or meta_info.get("language")
        or payload.language
    )
    append_message(user["sub"], conv_id, "user", payload.message, resolved_lang, provenance="patient_provided")

    def event_stream():
        rag_active = not getattr(settings, "chat_only_mode", False)
        if refusal is not None:
            append_message(user["sub"], conv_id, "assistant", str(refusal["reply"]), resolved_lang, provenance=str(refusal["provenance"]), citations=[])
            yield f"data: {json.dumps({'type': 'meta', 'conversation_id': conv_id, 'language': resolved_lang, 'citations': [], 'provenance': refusal['provenance'], 'rag_active': refusal.get('rag_active', rag_active), 'pending_action': None, 'meta': {}})}\n\n"
            yield f"data: {json.dumps({'type': 'delta', 'delta': refusal['reply']})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': conv_id, 'language': resolved_lang, 'reply': refusal['reply'], 'provenance': refusal['provenance'], 'rag_active': refusal.get('rag_active', rag_active), 'fallback_used': False, 'pending_action': None, 'meta': {}})}\n\n"
            return

        assert req_obj is not None and stream_iter is not None
        prov = "evidence_supported" if citations else "ai_suggested"
        eff_intent = str(meta_info.get("intent") or turn_intent)
        miss_pat = bool(meta_info.get("missing_patient_record", False))
        lang_res_obj = meta_info.get("lang_res")
        yield f"data: {json.dumps({'type': 'meta', 'request_id': req_obj.request_id, 'conversation_id': conv_id, 'language': resolved_lang, 'intent': eff_intent, 'citations': citations, 'provenance': prov, 'rag_active': rag_active, 'pending_action': None, 'meta': {}})}\n\n"
        collected: list[str] = []
        try:
            for chunk in stream_iter:
                if chunk.delta:
                    collected.append(chunk.delta)
                    yield f"data: {json.dumps({'type': 'delta', 'request_id': chunk.request_id, 'delta': chunk.delta})}\n\n"
                if chunk.done:
                    raw_reply = "".join(collected).strip()
                    repaired_reply = raw_reply
                    if lang_res_obj is not None and raw_reply:
                        repaired_reply = assistant_adapter._repair_reply_if_needed(
                            raw_reply,
                            user_message=payload.message,
                            lang_res=lang_res_obj,
                            intent=eff_intent,
                            urgent_red_flag=bool(meta_info.get("urgent_red_flag", False)),
                            model=chunk.model or req_obj.model,
                        )
                    full_reply = assistant_adapter._validate_generated_reply(
                        repaired_reply,
                        resolved_lang,
                        citations,
                        payload.message,
                        intent=eff_intent,
                        urgent_red_flag=bool(meta_info.get("urgent_red_flag", False)),
                        missing_patient_record=miss_pat,
                    )
                    if full_reply != raw_reply and full_reply.startswith(raw_reply):
                        yield f"data: {json.dumps({'type': 'delta', 'request_id': chunk.request_id, 'delta': full_reply[len(raw_reply):]})}\n\n"
                    if full_reply:
                        append_message(user["sub"], conv_id, "assistant", full_reply, resolved_lang, provenance=prov, citations=citations)
                    yield f"data: {json.dumps({'type': 'done', 'request_id': chunk.request_id, 'conversation_id': conv_id, 'language': resolved_lang, 'intent': eff_intent, 'reply': full_reply, 'provenance': prov, 'rag_active': rag_active, 'telemetry': chunk.telemetry, 'citations': citations, 'pending_action': None, 'meta': {}})}\n\n"
        except AIProviderError as exc:
            yield f"data: {json.dumps({'type': 'error', 'request_id': req_obj.request_id, 'code': exc.code, 'message': exc.user_message})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/rppg/measurements")
def list_rppg_measurements(patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    rppg = []
    with sqlite_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM vital_measurements WHERE patient_id=? AND pulse_bpm IS NOT NULL ORDER BY measured_at DESC",
            (resolved_pid,),
        ).fetchall()
        for r in rows:
            notes_txt = r["notes"] or ""
            ref_match = re.search(r"Reference device BPM:\s*(\d+)", notes_txt)
            rppg.append(
                {
                    "id": r["id"],
                    "timestamp": r["measured_at"][:16].replace("T", " "),
                    "bpm": r["pulse_bpm"],
                    "sqi": r["signal_quality"] or r["confidence_level"],
                    "mode": "Validated Device"
                    if r["device_source"] == "validated_device"
                    else (r["confidence_level"] or "Contactless rPPG Estimate"),
                    "device_source": r["device_source"],
                    "referenceBpm": int(ref_match.group(1)) if ref_match else None,
                }
            )
    return {"patient_id": resolved_pid, "rppgMeasurements": rppg}


@router.post("/rppg/measurements")
def log_rppg_measurement(payload: RppgLogCreate, patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    vit_id = f"vit-{secrets.token_hex(5)}"
    ts = now_iso()
    with sqlite_db.connect() as conn:
        conn.execute(
            "INSERT INTO vital_measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (vit_id, resolved_pid, ts, None, None, None, None, None, payload.bpm, None, None, None, "rppg_estimate", payload.sqi, payload.mode, f"Reference device BPM: {payload.referenceBpm}" if payload.referenceBpm else "Contactless rPPG log"),
        )
    return {"measurement": {"id": vit_id, "timestamp": ts[:16].replace("T", " "), **payload.model_dump()}}


@router.post("/workspace/reset")
def reset_workspace(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    if settings.app_env == "production":
        raise HTTPException(status_code=403, detail="Workspace reset is disabled in production.")
    require_admin(user)
    sqlite_db.reset()
    return {"status": "reset", "patient_id": DEFAULT_PATIENT_ID}


# ---------------------------------------------------------------------------
# Approved Medical Knowledge RAG Management (Upload, List, Approve, Reject)
# ---------------------------------------------------------------------------

@router.post("/rag/knowledge/upload")
async def upload_medical_knowledge(
    file: UploadFile = File(...),
    title: str = Form(...),
    author_org: str = Form(""),
    source_url: str = Form(""),
    publication_date: str = Form(""),
    last_reviewed_date: str = Form(""),
    medical_topic: str = Form("general"),
    jurisdiction: str = Form("India"),
    evidence_type: str = Form("clinical_guideline"),
    expiry_date: str = Form(""),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Upload a PDF/TXT medical reference document into Qdrant (pending approval by default)."""
    if user.get("role") not in ("clinician", "admin"):
        raise HTTPException(status_code=403, detail="Only clinicians or admins may upload medical knowledge sources.")
    raw = await file.read()
    text = extract_document_text(raw, file.filename or "")
    if not text:
        raise HTTPException(status_code=400, detail="Could not extract readable text from PDF/TXT file.")

    source_id = f"src-{secrets.token_hex(6)}"
    ts = now_iso()
    meta = {
        "author_org": sanitize_text(author_org, 160),
        "source_url": sanitize_text(source_url, 300),
        "publication_date": sanitize_text(publication_date, 32),
        "last_reviewed_date": sanitize_text(last_reviewed_date, 32),
        "medical_topic": sanitize_text(medical_topic, 80),
        "jurisdiction": sanitize_text(jurisdiction, 80),
        "evidence_type": sanitize_text(evidence_type, 80),
        "approval_status": "pending",
        "expiry_date": sanitize_text(expiry_date, 32),
    }
    chunk_count = medical_knowledge_rag.index_document(
        source_id=source_id,
        title=sanitize_text(title, 200),
        text=text,
        metadata=meta,
    )
    with sqlite_db.connect() as conn:
        conn.execute(
            """
            INSERT INTO medical_knowledge_sources
            (source_id, title, author_org, source_url, publication_date, last_reviewed_date,
             version, medical_topic, jurisdiction, evidence_type, approval_status, expiry_date,
             chunk_count, approved_by_user_id, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                source_id, sanitize_text(title, 200), meta["author_org"], meta["source_url"],
                meta["publication_date"], meta["last_reviewed_date"], "1.0",
                meta["medical_topic"], meta["jurisdiction"], meta["evidence_type"],
                "pending", meta["expiry_date"], chunk_count, "", ts, ts,
            ),
        )
    log_audit(user["sub"], user["role"], "upload_medical_knowledge", "medical_knowledge_sources", source_id, None, "allowed")
    return {"source_id": source_id, "title": sanitize_text(title, 200), "approval_status": "pending", "chunk_count": chunk_count}


@router.get("/rag/knowledge/sources")
def list_medical_knowledge_sources(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    with sqlite_db.connect() as conn:
        rows = conn.execute("SELECT * FROM medical_knowledge_sources ORDER BY created_at DESC").fetchall()
    return {"sources": [dict(r) for r in rows]}


@router.post("/rag/knowledge/{source_id}/approve")
def approve_medical_knowledge(source_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    if user.get("role") not in ("clinician", "admin"):
        raise HTTPException(status_code=403, detail="Only clinicians or admins may approve medical knowledge sources.")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT source_id FROM medical_knowledge_sources WHERE source_id = ?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Medical knowledge source not found.")
        conn.execute(
            "UPDATE medical_knowledge_sources SET approval_status='approved', approved_by_user_id=?, last_reviewed_date=?, updated_at=? WHERE source_id=?",
            (user["sub"], ts[:10], ts, source_id),
        )
    medical_knowledge_rag.set_approval_status(source_id, "approved")
    log_audit(user["sub"], user["role"], "approve_medical_knowledge", "medical_knowledge_sources", source_id, None, "allowed")
    return {"source_id": source_id, "approval_status": "approved"}


@router.get("/rag/status")
def rag_status_endpoint(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    return get_rag_status()


@router.post("/rag/sync")
def rag_sync_endpoint(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    sync_summary = sync_rag_with_sqlite()
    log_audit(user["sub"], user["role"], "rag_sync", "qdrant_knowledge", "all", None, "allowed")
    return {"status": "synced", **sync_summary, "rag": get_rag_status()}


@router.post("/rag/ask")
def rag_ask_endpoint(
    payload: RagAskQuery,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    patient_id = _resolve_assistant_patient_id(user, payload.patient_id)
    check_patient_access(user, patient_id, mode="read")
    try:
        res = medical_knowledge_rag.answer_query(
            patient_id=patient_id,
            query=payload.query,
            limit=payload.limit,
            model=payload.model,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message) from exc
    log_audit(user["sub"], user["role"], "rag_ask", "qdrant_knowledge", patient_id, patient_id, "allowed")
    return {"patient_id": patient_id, "query": payload.query, **res}


@router.post("/rag/knowledge/{source_id}/reject")
def reject_medical_knowledge(source_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    if user.get("role") not in ("clinician", "admin"):
        raise HTTPException(status_code=403, detail="Only clinicians or admins may reject medical knowledge sources.")
    ts = now_iso()
    with sqlite_db.connect() as conn:
        row = conn.execute("SELECT source_id FROM medical_knowledge_sources WHERE source_id = ?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Medical knowledge source not found.")
        conn.execute(
            "UPDATE medical_knowledge_sources SET approval_status='rejected', updated_at=? WHERE source_id=?",
            (ts, source_id),
        )
    medical_knowledge_rag.set_approval_status(source_id, "rejected")
    log_audit(user["sub"], user["role"], "reject_medical_knowledge", "medical_knowledge_sources", source_id, None, "allowed")
    return {"source_id": source_id, "approval_status": "rejected"}
