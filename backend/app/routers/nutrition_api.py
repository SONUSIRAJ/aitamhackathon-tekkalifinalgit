"""
Nutrition Intelligence & Calorie Calculator API Router.

All endpoints enforce:
  - Server-side authentication (get_current_user)
  - Patient-level authorization (check_patient_access)
  - Rate limiting & audit logging
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from app.services.nutrition_ai_service import (
    ask_nutrition_ai,
    get_nutrition_chat_history,
    get_nutrition_preferences,
    get_or_generate_meal_plan,
    get_patient_report_insights,
    generate_nutrition_recommendations,
    recognize_food_from_image,
    set_nutrition_preferences,
)
from app.services.nutrition_service import (
    calculate_food_nutrition,
    calculate_recipe_nutrition,
    check_food_allergies_for_patient,
    delete_food_log_entry,
    get_daily_food_log,
    get_food_diary_history,
    log_food_entry,
    search_foods,
    update_food_log_entry,
)
from app.services.security import check_patient_access, enforce_rate_limit, get_current_user, log_audit

router = APIRouter(prefix="/api/nutrition", tags=["Nutrition Intelligence"])


class PortionCalcRequest(BaseModel):
    food_id: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0, le=10000)
    unit: str = Field(default="g", min_length=1, max_length=32)
    patient_id: Optional[str] = "PT-SR-0042"


class RecipeIngredientInput(BaseModel):
    food_id: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0, le=10000)
    unit: str = Field(default="g", min_length=1, max_length=32)


class RecipeCalcRequest(BaseModel):
    recipe_name: Optional[str] = "Custom Recipe"
    servings: float = Field(default=1.0, gt=0, le=100)
    ingredients: List[RecipeIngredientInput] = Field(min_length=1, max_length=50)
    patient_id: Optional[str] = "PT-SR-0042"


class FoodLogCreateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    food_id: str = Field(min_length=1, max_length=100)
    quantity: float = Field(gt=0, le=10000)
    unit: str = Field(default="serving", min_length=1, max_length=32)
    meal_type: str = Field(default="lunch", min_length=1, max_length=32)
    log_date: Optional[str] = None


@router.get("/foods")
def api_search_foods(
    request: Request,
    query: str = Query(default="", max_length=120),
    category: str = Query(default="", max_length=50),
    region: str = Query(default="", max_length=50),
    limit: int = Query(default=25, ge=1, le=50),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=120, window_seconds=60)
    items = search_foods(query=query, category=category, region=region, limit=limit)
    return {"count": len(items), "foods": items}


@router.post("/calculate")
def api_calculate_portion(
    payload: PortionCalcRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=120, window_seconds=60)
    if payload.patient_id:
        check_patient_access(user, payload.patient_id, mode="read")
    try:
        res = calculate_food_nutrition(payload.food_id, payload.quantity, payload.unit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    warnings = (
        check_food_allergies_for_patient(payload.patient_id, res["allergens"], res["food_name"])
        if payload.patient_id
        else []
    )
    return {**res, "allergy_warnings": warnings}


@router.post("/recipe")
def api_calculate_recipe(
    payload: RecipeCalcRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    if payload.patient_id:
        check_patient_access(user, payload.patient_id, mode="read")
    try:
        res = calculate_recipe_nutrition(
            ingredients=[ing.model_dump() for ing in payload.ingredients],
            servings=payload.servings,
            patient_id=payload.patient_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"recipe_name": payload.recipe_name or "Custom Recipe", **res}


@router.get("/log")
def api_get_food_log(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    log_date: Optional[str] = Query(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=90, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_daily_food_log(patient_id=patient_id, log_date=log_date)


@router.post("/log")
def api_add_food_log(
    payload: FoodLogCreateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    try:
        entry = log_food_entry(
            patient_id=payload.patient_id,
            food_id=payload.food_id,
            quantity=payload.quantity,
            unit=payload.unit,
            meal_type=payload.meal_type,
            log_date=payload.log_date,
            created_by=user["sub"],
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    log_audit(user["sub"], user["role"], "nutrition_food_logged", "nutrition_food_logs", entry["id"], payload.patient_id, "allowed")
    return entry


@router.delete("/log/{entry_id}")
def api_delete_food_log(
    entry_id: str,
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="write")
    deleted = delete_food_log_entry(patient_id=patient_id, entry_id=entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Food log entry not found.")
    log_audit(user["sub"], user["role"], "nutrition_food_deleted", "nutrition_food_logs", entry_id, patient_id, "allowed")
    return {"deleted": True, "id": entry_id}


class PreferenceUpdateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    diet_type: str = Field(pattern="^(veg|non_veg)$")
    region_pref: str = "indian"
    notes: str = ""


class MealPlanGenerateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    diet_type: Optional[str] = None
    plan_type: str = Field(default="daily", pattern="^(daily|weekly)$")
    variation_seed: int = 0


class FoodDiaryUpdateRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    quantity: Optional[float] = Field(default=None, gt=0, le=10000)
    unit: Optional[str] = None
    meal_type: Optional[str] = None
    notes: Optional[str] = None


class NutritionChatRequest(BaseModel):
    patient_id: str = "PT-SR-0042"
    message: str = Field(min_length=1, max_length=800)


@router.get("/dashboard")
def api_nutrition_dashboard(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    prefs = get_nutrition_preferences(patient_id)
    reports = get_patient_report_insights(patient_id)
    recs = generate_nutrition_recommendations(patient_id, diet_type=prefs["diet_type"])
    meal_plan = get_or_generate_meal_plan(patient_id, diet_type=prefs["diet_type"])
    diary = get_daily_food_log(patient_id)
    chat_history = get_nutrition_chat_history(patient_id, limit=20)
    log_audit(user["sub"], user["role"], "nutrition_dashboard_view", "nutrition", patient_id, patient_id, "allowed")
    return {
        "patient_id": patient_id,
        "preferences": prefs,
        "report_insights": reports,
        "recommendations": recs,
        "meal_plan": meal_plan,
        "food_diary": diary,
        "chat_history": chat_history,
    }


@router.get("/report-insights")
def api_nutrition_report_insights(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_patient_report_insights(patient_id)


@router.get("/recommendations")
def api_nutrition_recommendations(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    diet_type: Optional[str] = Query(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return generate_nutrition_recommendations(patient_id, diet_type=diet_type)


@router.get("/food-preferences")
def api_get_food_preferences(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_nutrition_preferences(patient_id)


@router.put("/food-preferences")
def api_put_food_preferences(
    payload: PreferenceUpdateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=40, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    updated = set_nutrition_preferences(
        payload.patient_id,
        payload.diet_type,
        payload.region_pref,
        payload.notes,
    )
    log_audit(user["sub"], user["role"], "nutrition_pref_update", "nutrition_preferences", payload.patient_id, payload.patient_id, "allowed")
    return updated


@router.get("/meal-plan")
def api_get_meal_plan(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    plan_type: str = Query(default="daily"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_or_generate_meal_plan(patient_id, plan_type=plan_type)


@router.post("/meal-plan/generate")
@router.post("/meal-plan/regenerate")
def api_regenerate_meal_plan(
    payload: MealPlanGenerateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=40, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    plan = get_or_generate_meal_plan(
        patient_id=payload.patient_id,
        diet_type=payload.diet_type,
        variation_seed=payload.variation_seed,
        plan_type=payload.plan_type,
        force_regenerate=True,
    )
    log_audit(user["sub"], user["role"], "nutrition_meal_plan_gen", "nutrition_meal_plans", plan["id"], payload.patient_id, "allowed")
    return plan


@router.post("/food-recognition")
async def api_food_recognition(
    request: Request,
    file: UploadFile = File(...),
    patient_id: str = Form(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=25, window_seconds=60)
    check_patient_access(user, patient_id, mode="write")
    data = await file.read()
    try:
        res = recognize_food_from_image(
            patient_id=patient_id,
            image_bytes=data,
            filename=file.filename or "food.jpg",
            mime_type=file.content_type or "image/jpeg",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_audit(user["sub"], user["role"], "nutrition_food_recognition", "food_recognition_records", res["recognition_id"], patient_id, "allowed")
    return res


@router.get("/food-diary")
def api_get_food_diary(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    log_date: Optional[str] = Query(default=None),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=90, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_daily_food_log(patient_id=patient_id, log_date=log_date)


@router.get("/food-diary/history")
def api_get_food_diary_history(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    days: int = Query(default=7, ge=1, le=30),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return get_food_diary_history(patient_id=patient_id, days=days)


@router.post("/food-diary")
@router.post("/food-diary/manual")
def api_add_food_diary_entry(
    payload: FoodLogCreateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    try:
        entry = log_food_entry(
            patient_id=payload.patient_id,
            food_id=payload.food_id,
            quantity=payload.quantity,
            unit=payload.unit,
            meal_type=payload.meal_type,
            log_date=payload.log_date,
            created_by=user["sub"],
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_audit(user["sub"], user["role"], "nutrition_diary_add", "nutrition_food_logs", entry["id"], payload.patient_id, "allowed")
    return entry


@router.put("/food-diary/{entry_id}")
def api_update_food_diary_entry(
    entry_id: str,
    payload: FoodDiaryUpdateRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    try:
        updated = update_food_log_entry(
            patient_id=payload.patient_id,
            entry_id=entry_id,
            quantity=payload.quantity,
            unit=payload.unit,
            meal_type=payload.meal_type,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Food diary entry not found.")
    log_audit(user["sub"], user["role"], "nutrition_diary_update", "nutrition_food_logs", entry_id, payload.patient_id, "allowed")
    return updated


@router.delete("/food-diary/{entry_id}")
def api_delete_food_diary_entry(
    entry_id: str,
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="write")
    deleted = delete_food_log_entry(patient_id=patient_id, entry_id=entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Food diary entry not found.")
    log_audit(user["sub"], user["role"], "nutrition_diary_delete", "nutrition_food_logs", entry_id, patient_id, "allowed")
    return {"deleted": True, "id": entry_id}


@router.get("/chat")
def api_get_nutrition_chat(
    request: Request,
    patient_id: str = Query(default="PT-SR-0042"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")
    return {"patient_id": patient_id, "messages": get_nutrition_chat_history(patient_id)}


@router.post("/chat")
def api_post_nutrition_chat(
    payload: NutritionChatRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=30, window_seconds=60)
    check_patient_access(user, payload.patient_id, mode="write")
    try:
        res = ask_nutrition_ai(patient_id=payload.patient_id, message=payload.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_audit(user["sub"], user["role"], "nutrition_ai_chat", "nutrition_chat_history", res["id"], payload.patient_id, "allowed")
    return res
