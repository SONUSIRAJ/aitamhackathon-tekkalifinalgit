/**
 * Centralized, verified Inochi feature-status and safety registry.
 * Mirrors backend/app/services/feature_status.py so all UI pages stay consistent.
 */

export const PROJECT_IDENTITY = {
  name: 'Inochi',
  tagline: 'Detect to Protect',
  team: 'Team Inochi',
  institution: 'MVGR College of Engineering',
  classification: 'Student Healthcare Innovation Prototype'
};

export const CLINICAL_LIMITATIONS = [
  'Inochi does not independently diagnose diseases.',
  'Inochi does not prescribe or modify medicines.',
  'Disease-risk screening is not a confirmed diagnosis.',
  'The cardiovascular heuristic (CVD-Heuristic-Factor-Screen-v1) is not a validated clinical probability.',
  'Medical image AI inference is unavailable until specialist models are configured and evaluated.',
  'Contactless rPPG estimates pulse and requires validation against clinical equipment.',
  'Emergency symptoms require immediate medical assessment and must not wait for chatbot responses.'
];

export const FEATURE_STATUS_INVENTORY = [
  { id: 'patient_records', name: 'Patient Health Records', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Structured profile, history, medications, allergies, vitals, and documents backed by FastAPI and SQLite.' },
  { id: 'prescription_ocr', name: 'Prescription OCR', status: 'Partially operational', badgeClass: 'badge--ai', summary: 'PaddleOCR and selective TrOCR extraction work; optional OpenCV quality check and RapidFuzz matching depend on installed packages.' },
  { id: 'laboratory_ocr', name: 'Laboratory OCR', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Extracts lab panels, preserves laboratory units and reference intervals, and tracks historical trends.' },
  { id: 'medical_rag', name: 'Medical RAG & Qdrant', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Local Qdrant vector retrieval with nomic-embed-text embeddings and approved-source filtering.' },
  { id: 'patient_database', name: 'Patient Database', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'SQLite (subrosa.db) with patient-level access control and audit logging.' },
  { id: 'supabase_rls', name: 'Supabase Integration & RLS', status: 'Not configured', badgeClass: 'badge--extracted', summary: 'Not implemented in this application; access control is handled by FastAPI session and patient checks.' },
  { id: 'disease_risk', name: 'Disease-Risk Screening', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'IDRS, blood-pressure screening, and CVD-Heuristic-Factor-Screen-v1 (screening only, not a diagnosis).' },
  { id: 'symptom_investigation', name: 'Symptom Investigation', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Adaptive multi-turn symptom interview with persistent sessions and deterministic red-flag escalation.' },
  { id: 'medical_imaging', name: 'Medical Image Inference', status: 'Not configured', badgeClass: 'badge--extracted', summary: 'Upload and validation work, but specialist diagnostic model weights are not configured.' },
  { id: 'recommendations', name: 'Personalized Recommendations', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Evidence-linked checkup, specialty, and lifestyle suggestions with follow-up tracking.' },
  { id: 'contactless_rppg', name: 'Contactless rPPG', status: 'Experimental', badgeClass: 'badge--ai', summary: 'Pulse Scan estimates heart rate via webcam skin color changes; requires clinical validation.' },
  { id: 'discharge_sms', name: 'Discharge SMS', status: 'Planned', badgeClass: 'badge--extracted', summary: 'Stub automation contract only; no SMS gateway is connected.' },
  { id: 'voice_interaction', name: 'Voice Interaction', status: 'Operational and tested', badgeClass: 'badge--clinician', summary: 'Multilingual Whisper speech-to-text and TTS playback in English, Hindi, and Telugu.' }
];
