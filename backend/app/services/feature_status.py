"""Centralized, verified Inochi feature status & project information registry.

All status labels match the 5-tier audit classification:
- Operational and tested
- Partially operational
- Experimental
- Not configured
- Planned
"""

from __future__ import annotations

from typing import Dict, List

PROJECT_IDENTITY: Dict[str, str] = {
    "name": "Inochi",
    "tagline": "Detect to Protect",
    "team": "Team Inochi",
    "institution": "MVGR College of Engineering",
    "classification": "Student Healthcare Innovation Prototype",
}

CLINICAL_LIMITATIONS: List[str] = [
    "Inochi does not independently diagnose diseases.",
    "Inochi does not prescribe or modify medicines.",
    "Disease-risk screening is not a confirmed diagnosis.",
    "The cardiovascular heuristic (CVD-Heuristic-Factor-Screen-v1) is not a validated clinical probability.",
    "Medical image AI inference is unavailable until specialist models are configured and evaluated.",
    "Contactless rPPG estimates pulse from webcam video and requires validation against clinical equipment.",
    "Emergency symptoms require immediate medical assessment and must never wait for chatbot responses.",
]

PROVENANCE_TAGS: List[Dict[str, str]] = [
    {
        "tag": "patient_provided",
        "label": "Patient Provided",
        "meaning": "Information entered by the patient.",
    },
    {
        "tag": "extracted",
        "label": "Extracted from File",
        "meaning": "Information extracted from uploaded documents.",
    },
    {
        "tag": "evidence_supported",
        "label": "Evidence Supported",
        "meaning": "Information supported by an identifiable medical source.",
    },
    {
        "tag": "ai_suggested",
        "label": "AI Suggested",
        "meaning": "AI-generated interpretation or suggestion that has not been clinician-confirmed.",
    },
    {
        "tag": "clinician_confirmed",
        "label": "Clinician Confirmed",
        "meaning": "Information explicitly verified by an authorized healthcare professional.",
    },
]

FEATURE_STATUS_INVENTORY: List[Dict[str, str]] = [
    {
        "id": "patient_records",
        "name": "Patient Health Records",
        "status": "Operational and tested",
        "details": "Structured profile, medical/family history, medications, allergies, vitals, and document management via FastAPI and SQLite.",
    },
    {
        "id": "prescription_ocr",
        "name": "Prescription OCR",
        "status": "Partially operational",
        "details": "PaddleOCR + selective TrOCR pipeline works; optional OpenCV quality scoring and RapidFuzz drug matching depend on environment packages.",
    },
    {
        "id": "laboratory_ocr",
        "name": "Laboratory OCR",
        "status": "Operational and tested",
        "details": "Extracts lab panels, preserves reported units and reference ranges, and tracks historical trends.",
    },
    {
        "id": "medical_rag",
        "name": "Medical RAG & Qdrant",
        "status": "Operational and tested",
        "details": "Local Qdrant vector store with nomic-embed-text embeddings, approved-source filtering, and deduplicated citations.",
    },
    {
        "id": "patient_database",
        "name": "Patient Database",
        "status": "Operational and tested",
        "details": "SQLite (subrosa.db) with patient-level authorization, session auth, and audit logging.",
    },
    {
        "id": "supabase_rls",
        "name": "Supabase Integration & RLS",
        "status": "Not configured",
        "details": "Not implemented in this codebase; authorization is enforced by FastAPI session and patient-access controls.",
    },
    {
        "id": "disease_risk",
        "name": "Disease-Risk Screening",
        "status": "Operational and tested",
        "details": "Includes IDRS, blood-pressure screening, and CVD-Heuristic-Factor-Screen-v1 (screening only, not a diagnosis).",
    },
    {
        "id": "symptom_investigation",
        "name": "Symptom Investigation",
        "status": "Operational and tested",
        "details": "Adaptive multi-turn interview with persistent sessions, deterministic red-flag checks, and English/Hindi/Telugu support.",
    },
    {
        "id": "medical_imaging",
        "name": "Medical Image Inference",
        "status": "Not configured",
        "details": "Upload, validation, and quality checks exist, but specialist diagnostic model weights are not configured.",
    },
    {
        "id": "recommendations",
        "name": "Personalized Recommendations",
        "status": "Operational and tested",
        "details": "Evidence-linked checkup, specialty, and lifestyle guidance with persistent follow-up tracking.",
    },
    {
        "id": "contactless_rppg",
        "name": "Contactless rPPG",
        "status": "Experimental",
        "details": "Pulse Scan estimates heart rate from webcam skin color changes; requires clinical device validation.",
    },
    {
        "id": "discharge_sms",
        "name": "Discharge SMS",
        "status": "Planned",
        "details": "Stub automation contract only; no SMS gateway or n8n workflow is connected.",
    },
    {
        "id": "voice_interaction",
        "name": "Voice Interaction",
        "status": "Operational and tested",
        "details": "Groq Whisper transcription and Edge-TTS / browser playback in English, Hindi, and Telugu.",
    },
]


def get_project_documentation_summary() -> str:
    """Return a concise, verified project summary for project-info assistant queries."""
    status_lines = [f"- {f['name']}: {f['status']} ({f['details']})" for f in FEATURE_STATUS_INVENTORY]
    limits_lines = [f"- {item}" for item in CLINICAL_LIMITATIONS]
    prov_lines = [f"- {p['label']}: {p['meaning']}" for p in PROVENANCE_TAGS]
    return (
        f"{PROJECT_IDENTITY['name']} — {PROJECT_IDENTITY['team']}, "
        f"{PROJECT_IDENTITY['institution']} ({PROJECT_IDENTITY['classification']}).\n\n"
        "Verified Feature Status:\n" + "\n".join(status_lines) + "\n\n"
        "Clinical Safety Limitations:\n" + "\n".join(limits_lines) + "\n\n"
        "Five Provenance Tags:\n" + "\n".join(prov_lines)
    )
