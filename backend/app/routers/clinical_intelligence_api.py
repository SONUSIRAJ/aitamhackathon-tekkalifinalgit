"""
Clinical Intelligence API Router (Modules A, B, D, E, F, H).
Exposes FHIR R4 parsing, adaptive symptom interview, deterministic disease risk
screening, modality-gated medical image intake, and evidence-linked recommendations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from app.services.fhir_importer import parse_fhir_bundle
from app.services.image_intelligence import get_model_registry, inspect_medical_image, list_image_assessments
from app.services.recommendations import (
    generate_and_persist_recommendations,
    generate_recommendations,
    list_recommendations,
    update_recommendation_status,
)
from app.services.risk_engine import (
    assess_cvd_risk,
    assess_hypertension_risk,
    assess_idrs,
    gather_patient_risk_inputs,
    list_risk_assessments,
    save_risk_assessments,
)
from app.services.security import check_patient_access, enforce_rate_limit, get_current_user, log_audit
from app.services.symptom_interview import symptom_interview_service

router = APIRouter(prefix="/api/clinical", tags=["Clinical Intelligence"])
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class SymptomStartRequest(BaseModel):
    message: str = Field(min_length=1, max_length=600)
    language: str = Field(default="en", pattern="^(en|hi|te)$")
    patient_id: str = "PT-SR-0042"


class SymptomAnswerRequest(BaseModel):
    session_id: str = Field(min_length=4, max_length=64)
    answer: str = Field(min_length=1, max_length=600)


class RiskAssessRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    age: Optional[int] = Field(default=None, ge=0, le=120)
    sex: Optional[str] = None
    waist_cm: Optional[float] = Field(default=None, ge=30, le=250)
    bmi: Optional[float] = Field(default=None, ge=10, le=80)
    physical_activity: Optional[str] = None
    family_history_diabetes: Optional[str] = None
    family_history_htn: bool = False
    systolic_bp: Optional[int] = Field(default=None, ge=50, le=300)
    diastolic_bp: Optional[int] = Field(default=None, ge=30, le=200)
    smoker: Optional[bool] = None
    has_diabetes: Optional[bool] = None
    total_cholesterol_mg_dl: Optional[float] = Field(default=None, ge=50, le=800)


class RecommendationsRequest(BaseModel):
    risk_assessments: List[Dict[str, Any]] = Field(default_factory=list)
    abnormal_labs: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/fhir/parse")
def api_parse_fhir(bundle: Dict[str, Any], user: Dict[str, str] = Depends(get_current_user)) -> dict:
    try:
        parsed = parse_fhir_bundle(bundle)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_audit(user["sub"], user["role"], "parse_fhir_bundle", "fhir", "bundle", None, "allowed")
    return parsed


@router.post("/symptoms/start")
def api_start_symptom_interview(payload: SymptomStartRequest, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="read")
    res = symptom_interview_service.start_session(payload.patient_id, payload.message, payload.language)
    log_audit(user["sub"], user["role"], "symptom_interview_start", "symptom_sessions", res["session_id"], payload.patient_id, "allowed")
    return res


@router.get("/symptoms/session/{session_id}")
def api_get_symptom_session(session_id: str, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    try:
        patient_id = symptom_interview_service.get_session_patient_id(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    check_patient_access(user, patient_id, mode="read")
    return symptom_interview_service.get_session_state(session_id)


@router.post("/symptoms/answer")
def api_answer_symptom_interview(payload: SymptomAnswerRequest, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    try:
        patient_id = symptom_interview_service.get_session_patient_id(payload.session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    check_patient_access(user, patient_id, mode="read")
    try:
        return symptom_interview_service.submit_answer(payload.session_id, payload.answer)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/risk/assess")
def api_assess_risk(payload: RiskAssessRequest, request: Request, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="read")
    gathered = gather_patient_risk_inputs(payload.patient_id)
    age = payload.age if payload.age is not None else gathered.get("age")
    sex = payload.sex if payload.sex is not None else gathered.get("sex")
    waist_cm = payload.waist_cm
    bmi = payload.bmi if payload.bmi is not None else gathered.get("bmi")
    physical_activity = payload.physical_activity if payload.physical_activity is not None else gathered.get("physical_activity")
    fam_diab = payload.family_history_diabetes if payload.family_history_diabetes is not None else gathered.get("family_history_diabetes")
    fam_htn = payload.family_history_htn or bool(gathered.get("family_history_htn", False))
    sys_bp = payload.systolic_bp if payload.systolic_bp is not None else gathered.get("systolic_bp")
    dia_bp = payload.diastolic_bp if payload.diastolic_bp is not None else gathered.get("diastolic_bp")
    smoker = payload.smoker if payload.smoker is not None else gathered.get("smoker")
    has_diab = payload.has_diabetes if payload.has_diabetes is not None else gathered.get("has_diabetes")
    chol = payload.total_cholesterol_mg_dl if payload.total_cholesterol_mg_dl is not None else gathered.get("total_cholesterol_mg_dl")

    idrs = assess_idrs(age=age, waist_cm=waist_cm, sex=sex, physical_activity=physical_activity, family_history_diabetes=fam_diab)
    htn = assess_hypertension_risk(
        systolic_bp=sys_bp,
        diastolic_bp=dia_bp,
        age=age,
        bmi=bmi,
        family_history_htn=fam_htn,
        repeat_readings_count=max(1, len(gathered.get("recent_bp_readings", []))),
    )
    cvd = assess_cvd_risk(age=age, sex=sex, systolic_bp=sys_bp, smoker=smoker, has_diabetes=has_diab, total_cholesterol_mg_dl=chol)
    assessments = [idrs, htn, cvd]
    saved_ids = save_risk_assessments(payload.patient_id, assessments, gathered.get("sources", []))
    recommendations = generate_recommendations(risk_assessments=assessments)
    log_audit(user["sub"], user["role"], "risk_assess", "risk_assessments", payload.patient_id, payload.patient_id, "allowed")
    return {
        "patient_id": payload.patient_id,
        "assessment_ids": saved_ids,
        "sources": gathered.get("sources", []),
        "stale_warnings": gathered.get("stale_warnings", []),
        "assessments": assessments,
        "recommendations": recommendations,
    }


@router.get("/risk/history")
def api_risk_history(patient_id: str = "PT-SR-0042", user: Dict[str, str] = Depends(get_current_user)) -> dict:
    check_patient_access(user, patient_id, mode="read")
    return {"patient_id": patient_id, "history": list_risk_assessments(patient_id)}


@router.get("/images/registry")
def api_image_registry(user: Dict[str, str] = Depends(get_current_user)) -> dict:
    return {"models": get_model_registry()}


@router.get("/images/history")
def api_image_history(patient_id: str = "PT-SR-0042", user: Dict[str, str] = Depends(get_current_user)) -> dict:
    check_patient_access(user, patient_id, mode="read")
    return {"patient_id": patient_id, "assessments": list_image_assessments(patient_id)}


@router.post("/images/inspect")
async def api_inspect_medical_image(
    request: Request,
    file: UploadFile = File(...),
    modality: str = Form(...),
    patient_id: str = Form("PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    check_patient_access(user, patient_id, mode="upload")
    raw = await file.read()
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds maximum 10 MB upload limit.")
    res = inspect_medical_image(raw, modality=modality, filename=file.filename or "", patient_id=patient_id, persist=True)
    if not res.get("accepted"):
        raise HTTPException(status_code=400, detail=res.get("error", "Image rejected."))
    log_audit(user["sub"], user["role"], "inspect_medical_image", "medical_images", res["image_id"], patient_id, "allowed")
    return res


class RecommendationUpdateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    status: Optional[str] = Field(default=None, pattern="^(pending|completed|dismissed)$")
    review_status: Optional[str] = Field(default=None, pattern="^(pending_review|clinician_reviewed)$")


@router.post("/recommendations")
def api_recommendations(payload: RecommendationsRequest, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    return {"recommendations": generate_recommendations(payload.risk_assessments, payload.abnormal_labs)}


@router.post("/recommendations/generate")
def api_generate_personalized_recommendations(
    request: Request,
    patient_id: str = "PT-SR-0042",
    emergency_triggered: bool = False,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    recs = generate_and_persist_recommendations(patient_id, emergency_triggered=emergency_triggered)
    log_audit(user["sub"], user["role"], "generate_recommendations", "health_recommendations", patient_id, patient_id, "allowed")
    return {"patient_id": patient_id, "recommendations": recs}


@router.get("/recommendations")
def api_list_recommendations(patient_id: str = "PT-SR-0042", user: Dict[str, str] = Depends(get_current_user)) -> dict:
    check_patient_access(user, patient_id, mode="read")
    return {"patient_id": patient_id, "recommendations": list_recommendations(patient_id)}


@router.patch("/recommendations/{recommendation_id}")
def api_update_recommendation(
    recommendation_id: str,
    payload: RecommendationUpdateRequest,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    check_patient_access(user, payload.patient_id, mode="write")
    review_status = payload.review_status
    if review_status == "clinician_reviewed" and user.get("role") != "clinician":
        raise HTTPException(status_code=403, detail="Only clinicians may mark recommendations as clinician_reviewed.")
    updated = update_recommendation_status(recommendation_id, payload.patient_id, payload.status, review_status)
    if not updated:
        raise HTTPException(status_code=404, detail="Recommendation not found for this patient.")
    log_audit(user["sub"], user["role"], "update_recommendation", "health_recommendations", recommendation_id, payload.patient_id, "allowed")
    return updated


class MedicationSafetyRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    medications: List[str] = Field(default_factory=list)
    allergies: Optional[List[str]] = None
    include_patient_records: bool = True
    include_rag: bool = True


@router.post("/medication-safety")
def api_medication_safety(
    payload: MedicationSafetyRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Check medication normalization, duplicate active ingredients, drug-drug interactions,
    and allergy cross-sensitivity for a patient's active medicines and/or candidate list."""
    enforce_rate_limit(request, limit=40, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="read")

    meds_to_check: List[str] = list(payload.medications)
    allergies_to_check: List[str] = list(payload.allergies or [])

    if payload.include_patient_records:
        from app.db.sqlite_db import sqlite_db
        with sqlite_db.connect() as conn:
            med_rows = conn.execute(
                "SELECT medication_name, strength FROM medications WHERE patient_id = ? AND status = 'active'",
                (payload.patient_id,),
            ).fetchall()
            for r in med_rows:
                label = f"{r['medication_name']} {r['strength'] or ''}".strip()
                if label and label not in meds_to_check:
                    meds_to_check.append(label)
            if payload.allergies is None:
                alg_rows = conn.execute(
                    "SELECT allergen FROM allergies WHERE patient_id = ?",
                    (payload.patient_id,),
                ).fetchall()
                allergies_to_check.extend(str(a["allergen"]) for a in alg_rows if a["allergen"])

    from app.services.medicine_safety import analyze_medication_safety
    result = analyze_medication_safety(
        medications=meds_to_check,
        allergies=allergies_to_check,
        include_rag=payload.include_rag,
    )
    log_audit(user["sub"], user["role"], "medication_safety_check", "medications", payload.patient_id, payload.patient_id, "allowed")
    return {"patient_id": payload.patient_id, **result}


class FollowUpPlanCreateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    text: str = Field(min_length=2, max_length=300)
    due_date: str = Field(default="", max_length=32)
    item_type: str = Field(default="Checkup Plan", max_length=64)


class FollowUpToggleRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    completed: bool


@router.get("/risk-progress")
def api_risk_progress_summary(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    range: str = Query(default="3M", max_length=16),
    start_date: Optional[str] = Query(default=None, max_length=16),
    end_date: Optional[str] = Query(default=None, max_length=16),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Return aggregated Early Risk & Progress dashboard payload from real patient records."""
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    from app.services.risk_progress_service import build_risk_progress_summary
    summary = build_risk_progress_summary(
        patient_id=patient_id,
        range_key=range,
        start_date=start_date,
        end_date=end_date,
    )
    log_audit(user["sub"], user["role"], "view_risk_progress", "risk_assessments", patient_id, patient_id, "allowed")
    return summary


@router.post("/follow-ups")
def api_add_patient_followup(
    payload: FollowUpPlanCreateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Add a patient-confirmed follow-up or checkup plan item."""
    enforce_rate_limit(request, limit=40, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    from app.services.risk_progress_service import add_patient_followup_plan_item
    item = add_patient_followup_plan_item(
        patient_id=payload.patient_id,
        text=payload.text,
        due_date=payload.due_date,
        item_type=payload.item_type,
    )
    log_audit(user["sub"], user["role"], "add_followup_plan", "follow_ups", item["id"], payload.patient_id, "allowed")
    return {"followUp": item}


@router.patch("/follow-ups/{followup_id}")
def api_toggle_patient_followup(
    followup_id: str,
    payload: FollowUpToggleRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Toggle completion status on a patient's follow-up checklist item."""
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    from app.services.risk_progress_service import toggle_patient_followup_item
    updated = toggle_patient_followup_item(payload.patient_id, followup_id, payload.completed)
    if not updated:
        raise HTTPException(status_code=404, detail="Follow-up item not found for this patient.")
    log_audit(user["sub"], user["role"], "toggle_followup_plan", "follow_ups", followup_id, payload.patient_id, "allowed")
    return {"followUp": updated}
