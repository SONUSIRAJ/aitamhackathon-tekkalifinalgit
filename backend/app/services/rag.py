"""
RAG & PDF Knowledge Service using pypdf + Qdrant (Local On-Disk or Qdrant URL).

- Uses zero-Docker local on-disk Qdrant by default (or QDRANT_URL if configured).
- Keeps patient documents strictly scoped by `patient_id` metadata filters.
- Uses local Ollama semantic embeddings (`nomic-embed-text:latest`, 768-dim) via
  `ai_manager.embed` for both uploaded patient medical documents (`subrosa_patient_knowledge`)
  and curated medical knowledge (`aditya_medical_knowledge`), with an offline lexical
  fallback collection when Ollama embeddings are unreachable.
"""

from __future__ import annotations

import atexit
import hashlib
import io
import logging
import math
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from pypdf import PdfReader
from qdrant_client import QdrantClient, models

from app.ai.provider_manager import ai_manager
from app.ai.providers.base import AIProviderError, ChatMessage, ChatRequest
from app.config import settings
from app.db.sqlite_db import now_iso, sqlite_db

logger = logging.getLogger("subrosa.rag")

PATIENT_COLLECTION = "subrosa_patient_knowledge"
PATIENT_FALLBACK_COLLECTION = "subrosa_patient_knowledge_lexical"
MEDICAL_COLLECTION = "aditya_medical_knowledge"
DEFAULT_EMBED_DIM = 768
FALLBACK_VECTOR_SIZE = 256
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")

_QDRANT_LOCK = threading.RLock()
_SHARED_QDRANT_CLIENT: Optional[QdrantClient] = None


def _normalize_vector(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts: List[str]) -> List[List[float]]:
    """Generate unit-normalized semantic embeddings for *texts* via Ollama (`nomic-embed-text:latest`)."""
    if not texts:
        return []
    prepared = [t.strip() if t and t.strip() else " " for t in texts]
    vectors = ai_manager.embed(prepared)
    if not vectors or len(vectors) != len(prepared) or not isinstance(vectors[0], list):
        raise RuntimeError("Embedding generation failed for the provided texts.")
    return [_normalize_vector(vec) for vec in vectors]


def embed_text(text: str) -> List[float]:
    """Generate a unit-normalized semantic embedding for *text* via Ollama (`nomic-embed-text:latest`)."""
    if not text or not text.strip():
        return [0.0] * DEFAULT_EMBED_DIM
    return embed_texts([text])[0]


def _hash_embedding(text: str) -> List[float]:
    """Deterministic 256-dim bag-of-ngrams embedding used only as an offline fallback."""
    vec = [0.0] * FALLBACK_VECTOR_SIZE
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    for tok in tokens:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest()[:8], 16)
        vec[h % FALLBACK_VECTOR_SIZE] += 1.0
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                ht = int(hashlib.md5(tri.encode("utf-8")).hexdigest()[:8], 16)
                vec[ht % FALLBACK_VECTOR_SIZE] += 0.35
    return vec


def extract_pdf_with_pypdf(data: bytes) -> str:
    """Return plain text from a PDF binary via pypdf, collapsing whitespace."""
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        return re.sub(r"\s+", " ", "\n".join(pages)).strip()
    except Exception:
        return ""


def extract_pdf_text_streams(data: bytes) -> str:
    """Lightweight fallback parser for uncompressed PDF `(text) Tj` / `[(text)] TJ` operators."""
    raw = data.decode("latin-1", errors="ignore")
    chunks: List[str] = []
    for match in re.finditer(r"\(([^()\\]{2,200})\)\s*Tj", raw):
        cleaned = re.sub(r"\s+", " ", match.group(1)).strip()
        if cleaned:
            chunks.append(cleaned)
    return " ".join(chunks).strip()


def extract_document_text(data: bytes, filename: str = "") -> str:
    """Extract clean plain text from PDF or TXT/MD bytes."""
    lower = (filename or "").lower()
    if lower.endswith(".pdf") or data[:4] == b"%PDF":
        return extract_pdf_with_pypdf(data) or extract_pdf_text_streams(data)
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            return re.sub(r"\s+", " ", text).strip()
        except UnicodeDecodeError:
            continue
    return ""


def chunk_text(text: str, size: int = 650, overlap: int = 100) -> List[str]:
    """Sentence-aware sliding-window chunker for clean RAG passages."""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    chunks: List[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + size)
        if end < len(clean):
            window = clean[start:end]
            split_at = max(window.rfind(". "), window.rfind("? "), window.rfind("! "), window.rfind("। "))
            if split_at > size // 2:
                end = start + split_at + 1
        chunk = clean[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return chunks


def _close_shared_qdrant_client() -> None:
    global _SHARED_QDRANT_CLIENT
    with _QDRANT_LOCK:
        client = _SHARED_QDRANT_CLIENT
        _SHARED_QDRANT_CLIENT = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


atexit.register(_close_shared_qdrant_client)


def _get_shared_qdrant_client() -> QdrantClient:
    """Return a single shared QdrantClient instance so local on-disk `.lock` is never contended."""
    global _SHARED_QDRANT_CLIENT
    with _QDRANT_LOCK:
        if _SHARED_QDRANT_CLIENT is None:
            if settings.qdrant_url:
                _SHARED_QDRANT_CLIENT = QdrantClient(url=settings.qdrant_url)
            else:
                path = Path(settings.qdrant_path)
                path.mkdir(parents=True, exist_ok=True)
                _SHARED_QDRANT_CLIENT = QdrantClient(path=str(path))
        return _SHARED_QDRANT_CLIENT


def _collection_vector_size(client: QdrantClient, collection_name: str) -> Optional[int]:
    try:
        info = client.get_collection(collection_name)
        vectors = info.config.params.vectors
        return getattr(vectors, "size", None)
    except Exception:
        return None


def _recreate_collection_cleanly(collection_name: str, vector_size: int) -> QdrantClient:
    """Drop an incompatible local/remote collection (closing Windows SQLite lock first) and recreate it."""
    with _QDRANT_LOCK:
        client = _get_shared_qdrant_client()
        if client.collection_exists(collection_name):
            client.delete_collection(collection_name)
            if not settings.qdrant_url:
                _close_shared_qdrant_client()
                col_dir = Path(settings.qdrant_path) / "collection" / collection_name
                if col_dir.exists():
                    shutil.rmtree(col_dir, ignore_errors=True)
                client = _get_shared_qdrant_client()
        if not client.collection_exists(collection_name):
            client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE,
                ),
            )
        return client


def _chunk_label(chunk: Dict[str, Any]) -> str:
    return str(chunk.get("title") or chunk.get("file_name") or chunk.get("source_id") or chunk.get("document_id") or "Document")


_RAG_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "what", "when",
    "where", "which", "would", "could", "should", "about", "does", "did", "was",
    "were", "are", "been", "being", "will", "can", "into", "over", "after", "before",
    "your", "you", "our", "their", "his", "her", "report", "reports", "record", "records",
    "result", "results", "level", "levels", "value", "values", "test", "tests", "lab",
    "labs", "panel", "show", "tell", "give", "find", "check", "please", "normal", "range",
    "ranges", "latest", "recent", "uploaded", "document", "documents", "file", "pdf",
    "data", "mean", "means", "explain", "summarize", "summary", "my", "me", "is", "on",
    "in", "of", "to", "a", "an", "at", "by", "or", "if", "it", "be", "as",
    # Noise words that caused false mid-band RAG hits on non-medical/cross-topic queries
    "fiber", "fibre", "micro", "cloth", "language", "turn", "change", "switch", "line",
    "one", "answer", "answers", "side", "effect", "effects", "drug", "drugs", "tablet",
    "tablets", "used", "uses", "table", "good", "bad", "best", "better", "worst", "high",
    "low", "water", "cold", "hot", "warm", "cars", "car", "bike", "laptop", "arrow", "bow",
    "specs", "spec", "cause", "causes", "sign", "signs", "symptom", "symptoms", "disease",
    "condition", "conditions", "risk", "care", "management", "patient", "patients", "adult",
    "adults", "treatment", "india", "indian", "clinical", "manual", "guideline", "guidelines",
    "excerpt", "page", "study", "health", "medical", "overview", "control", "rate", "severe",
    "mild", "acute", "chronic", "type", "first", "second", "based", "using", "other", "more",
    "less", "some", "many", "much", "very", "like", "just", "really", "know", "need", "want",
    "make", "take", "help", "feeling", "getting", "having", "since", "yesterday", "today",
    "morning", "night", "days", "day", "week", "weeks", "month", "months", "ago", "still",
    "suggest", "recommend", "advice", "question", "questions", "sure", "okay", "right",
}

_BOILERPLATE_CHUNK_RE = re.compile(
    r"(isbn\s*978|all rights reserved|reproduced in any form|printed in india|"
    r"creative commons|this translation was not created|disclaimer along with|"
    r"acknowledg(?:e)?ments|suggested citation|cataloguing-in-publication|"
    r"table of contents|list of tables|list of figures|list of contributors|"
    r"visit our web portal|direct or indirect consequences|kindly visit|"
    r"without prior permission|©\s*(?:world health|indian council|icmr)|"
    r"shall be the binding and authentic edition|delimitation of its frontiers|"
    r"dotted lines on maps represent|warranty of any kind|name and affiliated institute)",
    flags=re.IGNORECASE,
)

_MEDICAL_SYNONYM_GROUPS = (
    {"hb", "hemoglobin", "haemoglobin"},
    {"anemia", "anaemia", "anemeia", "anaemic"},
    {"sugar", "glucose", "glycemic", "hba1c", "a1c", "diabetes", "diabetic"},
    {"cholesterol", "lipid", "lipids", "ldl", "hdl", "triglyceride", "triglycerides"},
    {"rx", "prescription", "prescribed", "medicine", "medicines", "medication", "medications", "tab"},
    {"bp", "hypertension", "pressure"},
    {"iron", "ferritin", "ferrous"},
    {"asthma", "salbutamol", "inhaler"},
    {"cbc", "hemogram", "haemogram"},
    {"rash", "rashes", "urticaria", "hives", "eczema", "dermatitis", "itching", "itchy"},
    {"cetirizine", "cetrizen", "certrizine", "cetrizine", "antihistamine", "antihistaminic", "antihistaminics"},
    {"kidney", "renal", "creatinine", "ckd", "uacr", "bun", "urea"},
    {"liver", "hepatic", "alt", "sgpt", "ast", "sgot", "bilirubin", "alp", "ggt"},
    {"thyroid", "tsh", "t3", "t4", "ft3", "ft4", "hypothyroid", "hyperthyroid"},
    {"headache", "migraine", "cephalgia"},
    {"fever", "pyrexia"},
    {"cough", "rhinitis", "sinusitis", "rhinosinusitis"},
    {"b12", "cobalamin"},
    {"folate", "folic"},
    {"ecg", "ekg", "rbbb", "crbbb", "irbbb", "lbbb", "clbbb", "ilbbb", "arrhythmia", "bradycardia", "afib"},
)

_ENTITY_GROUPS: Dict[str, set[str]] = {
    "vitamin_b12": {"vitamin b12", "b12", "cobalamin"},
    "vitamin_d": {"vitamin d", "vit d", "vitd", "cholecalciferol"},
    "ferritin": {"ferritin"},
    "folate": {"folate", "folic acid", "folic"},
    "hemoglobin": {"hemoglobin", "haemoglobin", "hb", "hct", "hematocrit", "haematocrit"},
    "cbc": {"cbc", "hemogram", "haemogram", "mcv", "mch", "rdw", "platelet", "platelets", "wbc", "rbc"},
    "cholesterol": {"cholesterol", "lipid", "lipids", "ldl", "hdl", "triglyceride", "triglycerides"},
    "glucose": {"glucose", "fasting glucose", "blood sugar", "hba1c", "a1c", "glycohemoglobin"},
    "creatinine": {"creatinine", "uacr", "bun", "urea", "uric acid", "ckd", "egfr"},
    "liver_panel": {"alt", "sgpt", "ast", "sgot", "bilirubin", "alp", "ggt", "albumin", "lft"},
    "thyroid_panel": {"tsh", "t3", "t4", "ft3", "ft4", "thyroglobulin", "tpo"},
    "metformin": {"metformin", "metformine"},
    "cetirizine": {"cetirizine", "cetrizen", "certrizine", "cetrizine"},
    "paracetamol": {"paracetamol", "paracetmol", "acetaminophen"},
    "ibuprofen": {"ibuprofen", "ibuprofin"},
    "amoxicillin": {"amoxicillin", "amoxcillin"},
    "aspirin": {"aspirin"},
    "atorvastatin": {"atorvastatin", "atorvastin"},
    "amlodipine": {"amlodipine"},
    "omeprazole": {"omeprazole", "omeprazol"},
    "pantoprazole": {"pantoprazole", "pantaprazole"},
    "azithromycin": {"azithromycin", "azithromicin"},
    "insulin": {"insulin"},
    "salbutamol": {"salbutamol", "albuterol"},
    "levothyroxine": {"levothyroxine"},
    "losartan": {"losartan"},
    "ferrous": {"ferrous", "ferrous ascorbate"},
    "linezolid": {"linezolid"},
}

_HIGH_CONF_SEMANTIC_SCORE = 0.74
_MED_KNOWLEDGE_FLOOR = 0.50
_PATIENT_DOC_FLOOR = 0.48

_FOLLOWUP_CUE_RE = re.compile(
    r"\b(since|yesterday|today|morning|tonight|last night|ago|days?|hours?|weeks?|months?|"
    r"getting\s+worse|worsening|worse|better|same|still|again|more|also|and\s+now|"
    r"after\s+(?:eating|waking|walking|running|medicine|tablet)|it'?s|its|that|this|they|"
    r"hurts?\s+more|started|continues?|persists?|mild|severe|constant|occasional)\b",
    flags=re.IGNORECASE,
)

_LANG_SWITCH_INTENT_RE = re.compile(
    r"\b(?:(?:turn|switch|change|convert|translate|speak|reply|talk|explain|answer|write)(?:\s+(?:it|this|the|language|to|into|in))*)\s+(?:telugu|hindi|english)\b|"
    r"\b(?:can\s+you\s+(?:change\s+)?the\s+language|language\s+change|which\s+language)\b|"
    r"\b(?:telugu|hindi|english)\s+(?:language|please|lo|mein|me)\b|తెలుగులో|हिन्दी\s*में|हिंदी\s*में",
    flags=re.IGNORECASE,
)

_PERSONAL_RECORD_INTENT_RE = re.compile(
    r"\b(?:my|mine)\s+(?:[a-z0-9]+\s+){0,2}(?:report|reports|record|records|lab|labs|panel|cbc|blood\s+test|"
    r"result|results|value|values|level|levels|hemoglobin|haemoglobin|hb|ferritin|folate|b12|vitamin|"
    r"glucose|sugar|hba1c|a1c|cholesterol|ldl|hdl|triglycerides?|creatinine|kidney|liver|alt|ast|sgpt|sgot|"
    r"bilirubin|tsh|t3|t4|thyroid|platelet|wbc|rbc|prescription|prescriptions|rx|medicine|medicines|"
    r"medication|medications|scan|scans|pulse|heart\s+rate|bpm|bp|blood\s+pressure|allergy|allergies|"
    r"profile|history|appointment|appointments|doctor\s+prescribed?)\b|"
    r"\b(?:what\s+did\s+my\s+doctor\s+prescribe|on\s+my\s+(?:cbc|lab|blood|report|scan)|uploaded\s+(?:report|record|pdf|file))\b",
    flags=re.IGNORECASE,
)

_SYMPTOM_INTENT_RE = re.compile(
    r"\b(?:i\s+(?:have|got|am\s+(?:having|getting|feeling|experiencing)|feel|'ve\s+got|'m\s+(?:having|getting|feeling))|my\s+(?:head|stomach|chest|back|throat|skin|arm|leg|eye|eyes|ear|ears|knee|neck|jaw|tummy|belly|heart|body|hand|foot|feet|face|lips?|tongue|nose|chest)\s+(?:is|are|hurts?|aches?|swelled|swollen|itching|burning|paining|racing)|experiencing|suffering\s+from)\b.*"
    r"\b(?:fever|headache|head\s+ache|ache|pain|hurts?|hurt|rash|rashes|itch|itchy|itching|hives|swelling|swollen|"
    r"cough|coughing|cold|sneeze|sneezing|sore\s+throat|runny\s+nose|nausea|vomit|vomiting|diarrhea|diarrhoea|loose\s+motion|"
    r"constipation|dizzy|dizziness|lightheaded|weak|weakness|tired|fatigue|tiredness|exhausted|breathless|short\s+of\s+breath|"
    r"chest\s+pain|palpitations?|heart\s+racing|cramp|cramps|burning|numb|numbness|tingling|blurry|blurred|chills|sweating|"
    r"stomach|acidity|gas|bloating|bleeding|bruise|bruising|bp\s+high|sugar\s+high|anemeia|anemia|anaemia|infection|allergy|allergic)\b|"
    r"\b(?:got\s+(?:a\s+)?(?:fever|headache|rash|rashes|cold|cough|allergy|infection|pain)|"
    r"severe\s+(?:head\s*ache|pain|fever|cough|rash|swelling|fatigue|weakness|dizziness|nausea)|"
    r"sievere\s+(?:head\s*ache|pain)|talanoppi|thalanoppi|jwaram|bukhar|khansi|dard|chakkar|thakan)\b|"
    r"(?:తలనొప్పి|జ్వరం|దగ్గు|నొప్పి|వాంతులు|విరోచనాలు|సिर\s*दर्द|बुखार|खांसी|दर्द|चक्कर|थकान|खुजली|चकत्ते)",
    flags=re.IGNORECASE,
)

_MEDICAL_INFO_INTENT_RE = re.compile(
    r"\b(?:symptom|symptoms|disease|condition|disorder|syndrome|infection|diagnosis|diagnosed|treatment|"
    r"therapy|medicine|medicines|medication|medications|drug|drugs|tablet|tablets|pill|pills|capsule|syrup|"
    r"ointment|ointments|cream|creams|inhaler|vaccine|antibiotic|antibiotics|antihistamine|painkiller|"
    r"side\s+effect|side\s+effects|interaction|interactions|adverse|dosage|dose|overdose|allergy|allergies|"
    r"rash|rashes|hives|eczema|acne|psoriasis|fungal|fever|headache|migraine|cough|asthma|copd|flu|cold|"
    r"diabetes|diabetic|insulin|glucose|blood\s+sugar|hba1c|a1c|cholesterol|lipid|ldl|hdl|triglyceride|"
    r"hypertension|blood\s+pressure|bp|heart|cardiac|cardiovascular|stroke|ecg|ekg|arrhythmia|afib|"
    r"bradycardia|tachycardia|rbbb|lbbb|angina|infarction|chest|pulse|bpm|kidney|renal|creatinine|ckd|"
    r"urea|bun|uacr|dialysis|liver|hepatic|hepatitis|fatty\s+liver|alt|ast|sgpt|sgot|bilirubin|alp|ggt|"
    r"thyroid|hypothyroid|hyperthyroid|tsh|t3|t4|ft4|ft3|goiter|iodine|anemia|anaemia|anemeia|cbc|"
    r"hemoglobin|haemoglobin|hb|ferritin|iron|folate|folic|vitamin|b12|calcium|potassium|sodium|zinc|"
    r"protein|nutrition|nutrient|nutrients|diet|dietary|calorie|calories|spinach|lentil|lentils|dal|food|foods|"
    r"icd[- ]?11|icd[- ]?10|icd|loinc|snomed|ptb[- ]?xl|nhanes|sider|faers|icmr|who|guideline|guidelines|"
    r"clinic|doctor|hospital|emergency|sos|108|112|first\s+aid|cpr|pregnant|pregnancy|child|pediatric|"
    r"mental\s+health|anxiety|depression|sleep|insomnia|stress|dehydration|hydration|ors|wound|burn|fracture|"
    r"arthritis|ulcer|gastritis|gerd|acidity|constipation|diarrhea|vomiting|nausea|dizziness|vertigo|fatigue|"
    r"cetirizine|cetrizen|certrizine|cetrizine|metformin|paracetamol|ibuprofen|amoxicillin|aspirin|"
    r"atorvastatin|amlodipine|omeprazole|pantoprazole|azithromycin|salbutamol|levothyroxine|losartan|ferrous|"
    r"lab|labs|blood\s+test|biopsy|xray|x-ray|mri|ct\s+scan|ultrasound|health|medical|clinical|wellness|fitness|"
    r"organ|immune|immunity|hormone|enzyme|cell|cells|red\s+blood|white\s+blood|platelet|platelets|cancer|tumor)\b|"
    r"(?:మందు|మందులు|వ్యాధి|రక్త|ఆరోగ్యం|వైద్య|दवा|दवाई|बीमारी|खून|स्वास्थ्य|डॉक्टर|इलाज|लक्षण)",
    flags=re.IGNORECASE,
)


def extract_specific_medical_entities(query: str) -> List[str]:
    """Return canonical specific test/drug entity IDs mentioned in *query*."""
    low = re.sub(r"\s+", " ", (query or "").lower()).strip()
    if not low:
        return []
    found: List[str] = []
    for entity_id, aliases in _ENTITY_GROUPS.items():
        if any(re.search(rf"\b{re.escape(a)}\b", low) for a in aliases):
            found.append(entity_id)
    return found


def classify_query_intent(message: str, history: Optional[List[Dict[str, Any]]] = None) -> str:
    """
    Deterministic intent gate used to ensure RAG, structured DB lookups, and prompt
    rules only fire on the right query types (never forcing medical RAG onto trivia).
    """
    raw = (message or "").strip()
    low = " ".join(raw.lower().strip("!?.,:; ").split())
    if not low:
        return "greeting"

    # Pure greetings / small talk
    pure_greetings = {
        "hi", "hii", "hiii", "hello", "hey", "yo", "hola", "ok", "okay", "thanks",
        "thank you", "thank you so much", "good morning", "good afternoon", "good evening",
        "good night", "how are you", "how are you doing", "whats up", "what's up",
        "bye", "goodbye", "hi there", "hello there", "hey there", "namaste", "namaskar",
        "नमस्ते", "नमस्कार", "हेलो", "हाय", "धन्यवाद", "शुक्रिया", "कैसे हो", "कैसे हैं",
        "ठीक है", "నమస్కారం", "నమస్తే", "హలో", "హాయ్", "ధన్యవాదాలు", "ఎలా ఉన్నారు",
        "బాగున్నారా", "ela unnaru", "bagunnara",
    }
    if low in pure_greetings:
        return "greeting"

    # Explicit language switch or language meta-question (unless also carrying a medical question)
    if _LANG_SWITCH_INTENT_RE.search(raw) and not _SYMPTOM_INTENT_RE.search(raw) and not _PERSONAL_RECORD_INTENT_RE.search(raw):
        return "language_switch"

    # Personal medical record / lab report question
    if _PERSONAL_RECORD_INTENT_RE.search(raw):
        # Distinguish symptom statement ("my head is hurting") from record question ("my hemoglobin level")
        if _SYMPTOM_INTENT_RE.search(raw) and not re.search(
            r"\b(?:report|record|lab|panel|cbc|result|value|level|prescription|scan|uploaded|hb|hemoglobin|haemoglobin|ferritin|b12|hba1c|cholesterol|creatinine|tsh)\b",
            low,
        ):
            return "symptom"
        return "personal_record"

    # Active symptom report (note: "my head hurts" / "i have got rashes" / "diagnosed with anemia and severe headache")
    if _SYMPTOM_INTENT_RE.search(raw):
        # Avoid classifying pure general-knowledge requests like "what is emergency" or "suggest ointments for rashes" as active symptom report
        if re.search(r"\b(?:what\s+is|what\s+are|define|explain|one\s+line|meaning\s+of|side\s+effects?\s+of|used\s+for|icd[- ]?11|how\s+do|suggest\s+me\s+any|recommend)\b", low) and not re.search(
            r"\b(?:i\s+have|i\s+got|i\s+am\s+having|i\s+am\s+getting|i\s+am\s+feeling|i\s+feel)\b",
            low,
        ):
            return "medical_info"
        return "symptom"

    # Explicit medical education / drug / nutrition / guideline / terminology query
    if _MEDICAL_INFO_INTENT_RE.search(raw) or extract_specific_medical_entities(raw):
        return "medical_info"

    # Short ambiguous follow-up (e.g. "since yesterday", "Ok, next?", "11.4?") inherits prior user turn intent.
    # Standalone "what is/are ..." questions never inherit prior symptom mode.
    words = raw.split()
    looks_standalone_question = bool(re.match(r"^(?:soo?\s+)?(?:what|who|where|when|why|which|how)\s+(?:is|are|was|were|do|does|did)\b", low))
    has_followup_cue = bool(_FOLLOWUP_CUE_RE.search(raw)) or bool(re.match(r"^\d+(?:\.\d+)?\??$", low)) or low in {"ok next", "next", "and", "more", "why", "explain more"}
    if history and not looks_standalone_question and (has_followup_cue or len(words) <= 2):
        for item in reversed(history):
            if item.get("role") == "user":
                prev_text = str(item.get("content") or "").strip()
                if prev_text and prev_text.lower() != raw.lower():
                    prev_intent = classify_query_intent(prev_text, history=None)
                    if prev_intent in ("symptom", "personal_record", "medical_info"):
                        if len(words) <= 3 and re.search(r"\b(?:vs|specs|cars?|bikes?|movies?|laptop|cloth|japan)\b", low):
                            break
                        return prev_intent
                    break

    return "non_medical"


def build_symptom_rag_query(message: str, history: Optional[List[Dict[str, Any]]] = None) -> str:
    """
    Build a clean vector-search query strictly from the user's message (plus the immediately
    preceding user message when the current message is a short follow-up like 'since yesterday').
    Never dumps the patient profile into the embedding query.
    """
    current = re.sub(r"\s+", " ", (message or "").strip())
    if not current or not history:
        return current[:360]

    words = current.split()
    is_short_followup = len(words) <= 6 or (
        len(words) <= 10 and bool(_FOLLOWUP_CUE_RE.search(current))
    )
    if not is_short_followup:
        return current[:360]

    prev_user = ""
    for item in reversed(history):
        if item.get("role") == "user":
            candidate = re.sub(r"\s+", " ", str(item.get("content") or "").strip())
            if candidate and candidate.lower() != current.lower():
                prev_user = candidate[:240]
                break
    if not prev_user:
        return current[:360]
    return f"{prev_user} {current}".strip()[:420]


def _extract_rag_keywords(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    out: set[str] = set()
    for tok in tokens:
        if tok in _RAG_STOPWORDS:
            continue
        if len(tok) >= 3 or tok in {"hb", "bp", "fe", "t3", "t4", "b1", "b6", "b9", "b12"}:
            norm = tok.replace("haem", "hem").replace("anaem", "anem")
            out.add(norm)
    return out


def _chunk_matches_entity(doc_text_low: str, entity_id: str) -> bool:
    aliases = _ENTITY_GROUPS.get(entity_id, set())
    return any(re.search(rf"\b{re.escape(a)}\b", doc_text_low) for a in aliases)


def is_chunk_relevant(chunk: Dict[str, Any], query: str = "", *, min_score: float = 0.45) -> bool:
    """
    Filter noisy, boilerplate, or cross-topic semantic matches strictly while keeping:
    - High-confidence semantic matches passing boilerplate & entity checks
    - Lexical fallback hits above 0.15
    - Cross-lingual non-ASCII queries (Hindi/Telugu) above max(min_score, 0.50)
    - Mid-band semantic matches with genuine non-generic keyword/synonym overlap
    """
    text = str(chunk.get("text") or "").strip()
    if not text:
        return False
    if _BOILERPLATE_CHUNK_RE.search(text):
        return False
    score = chunk.get("score")
    if score is None:
        return True
    try:
        num_score = float(score)
    except (TypeError, ValueError):
        return True

    if chunk.get("embed_model") == "lexical_fallback":
        return num_score > min(min_score, 0.15)
    if num_score <= min_score:
        return False
    if not query or not query.strip():
        return True

    is_patient_doc = chunk.get("source_type") == "patient_document" or bool(chunk.get("document_id"))
    effective_floor = max(min_score, _PATIENT_DOC_FLOOR if is_patient_doc else _MED_KNOWLEDGE_FLOOR)
    if num_score < effective_floor:
        return False

    doc_text = f"{_chunk_label(chunk)} {text}"
    doc_text_low = doc_text.lower()

    # Entity check prevents "What is my Vitamin B12?" matching CBC_Lipid_Panel
    # and prevents "what is metformin side effects?" matching hypertension guidelines.
    req_entities = extract_specific_medical_entities(query)
    if req_entities:
        has_entity = any(_chunk_matches_entity(doc_text_low, eid) for eid in req_entities)
        if not has_entity:
            if is_patient_doc:
                return False
            if num_score < 0.78:
                return False

    if num_score >= _HIGH_CONF_SEMANTIC_SCORE:
        return True
    if any(ord(ch) > 127 for ch in query):
        return True

    q_words = _extract_rag_keywords(query)
    if not q_words:
        return False
    d_words = _extract_rag_keywords(doc_text)
    if q_words & d_words:
        return True
    for qw in q_words:
        if len(qw) >= 5 and any(dw.startswith(qw[:5]) or qw.startswith(dw[:5]) for dw in d_words if len(dw) >= 5):
            return True
    for group in _MEDICAL_SYNONYM_GROUPS:
        norm_grp = {g.replace("haem", "hem").replace("anaem", "anem") for g in group}
        if (q_words & norm_grp) and (d_words & norm_grp):
            return True
    return False


def merge_rag_chunks(
    patient_chunks: Optional[List[Dict[str, Any]]],
    knowledge_chunks: Optional[List[Dict[str, Any]]],
    *,
    max_patient: int = 3,
    max_knowledge: int = 3,
    min_score: float = 0.05,
    query: str = "",
) -> List[Dict[str, Any]]:
    """
    Balance, filter, normalize, and deduplicate patient and approved medical chunks
    so neither source crowds the other out in prompt assembly or search output.
    """
    def _clean(items: Optional[List[Dict[str, Any]]], source_type: str, cap: int) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for raw in sorted(items or [], key=lambda x: float(x.get("score") or 0.0), reverse=True):
            text = str(raw.get("text") or "").strip()
            if not text:
                continue
            if min_score > 0.0 and not is_chunk_relevant(raw, query=query, min_score=min_score):
                continue
            normalized = dict(raw)
            normalized.setdefault("source_type", source_type)
            normalized.setdefault("file_name", _chunk_label(normalized))
            out.append(normalized)
            if len(out) >= cap:
                break
        return out

    pat_selected = _clean(patient_chunks, "patient_document", max_patient)
    med_selected = _clean(knowledge_chunks, "approved_medical_knowledge", max_knowledge)

    deduped: List[Dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in sorted(pat_selected + med_selected, key=lambda x: float(x.get("score") or 0.0), reverse=True):
        label = _chunk_label(item).strip().lower()
        page_num = item.get("page_number") if item.get("page_number") is not None else item.get("page")
        loc = f"p:{page_num}" if page_num is not None else f"c:{int(item.get('chunk_index', 0) or 0)}"
        key = (label, loc)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def build_patient_document_index_text(
    file_name: str,
    category: str,
    extracted_text: str,
    summary: str = "",
) -> str:
    """Build clean searchable document text from extracted text and non-boilerplate summaries."""
    ext_clean = (extracted_text or "").strip()
    sum_clean = (summary or "").strip()
    boilerplate_prefixes = (
        "original ",
        "marked ready for manual clinician visual verification",
        "no embedded digital text found",
        "image could not be decoded",
    )
    useful_summary = sum_clean if sum_clean and not sum_clean.lower().startswith(boilerplate_prefixes) else ""
    parts: List[str] = []
    if ext_clean:
        parts.append(ext_clean)
    if useful_summary and useful_summary not in ext_clean:
        parts.append(f"{file_name} ({category or 'Document'}) summary: {useful_summary}")
    return "\n".join(parts).strip()


# ---------------------------------------------------------------------------
# Patient-specific RAG service (uses PATIENT_COLLECTION with nomic-embed-text)
# ---------------------------------------------------------------------------
class PatientKnowledgeRAG:
    def __init__(self) -> None:
        self._vector_size: Optional[int] = None

    def _get_client(self) -> QdrantClient:
        return _get_shared_qdrant_client()

    def _ensure_semantic_collection(self, vector_size: int = DEFAULT_EMBED_DIM) -> QdrantClient:
        with _QDRANT_LOCK:
            client = self._get_client()
            if client.collection_exists(PATIENT_COLLECTION):
                existing_dim = _collection_vector_size(client, PATIENT_COLLECTION)
                if existing_dim and existing_dim != vector_size:
                    logger.info(
                        "Migrating %s from %s-dim legacy vectors to %s-dim semantic embeddings.",
                        PATIENT_COLLECTION,
                        existing_dim,
                        vector_size,
                    )
                    client = _recreate_collection_cleanly(PATIENT_COLLECTION, vector_size)
            else:
                client.create_collection(
                    collection_name=PATIENT_COLLECTION,
                    vectors_config=models.VectorParams(
                        size=vector_size,
                        distance=models.Distance.COSINE,
                    ),
                )
            self._vector_size = vector_size
            return client

    def _ensure_fallback_collection(self) -> QdrantClient:
        with _QDRANT_LOCK:
            client = self._get_client()
            if client.collection_exists(PATIENT_FALLBACK_COLLECTION):
                existing_dim = _collection_vector_size(client, PATIENT_FALLBACK_COLLECTION)
                if existing_dim and existing_dim != FALLBACK_VECTOR_SIZE:
                    client = _recreate_collection_cleanly(PATIENT_FALLBACK_COLLECTION, FALLBACK_VECTOR_SIZE)
            else:
                client.create_collection(
                    collection_name=PATIENT_FALLBACK_COLLECTION,
                    vectors_config=models.VectorParams(
                        size=FALLBACK_VECTOR_SIZE,
                        distance=models.Distance.COSINE,
                    ),
                )
            return client

    def _patient_hash_vector(self, text: str) -> List[float]:
        normalized = _normalize_vector(_hash_embedding(text))
        if len(normalized) != FALLBACK_VECTOR_SIZE:
            raise ValueError(f"Expected {FALLBACK_VECTOR_SIZE}-dim fallback vector, got {len(normalized)}")
        return normalized

    @staticmethod
    def _doc_selector(patient_id: str, document_id: str) -> models.FilterSelector:
        return models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(key="patient_id", match=models.MatchValue(value=patient_id)),
                    models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)),
                ]
            )
        )

    def index_document(self, patient_id: str, document_id: str, file_name: str, text: str) -> int:
        chunks = chunk_text(text)
        if not chunks:
            self.delete_document_vectors(patient_id, document_id)
            return 0
        try:
            vectors = embed_texts(chunks)
            dim = len(vectors[0])
            target_collection = PATIENT_COLLECTION
        except (AIProviderError, RuntimeError) as exc:
            logger.warning("Ollama embeddings unavailable for patient doc %s (%s); indexing into lexical fallback.", document_id, exc)
            vectors = [self._patient_hash_vector(c) for c in chunks]
            target_collection = PATIENT_FALLBACK_COLLECTION

        with _QDRANT_LOCK:
            if target_collection == PATIENT_COLLECTION:
                client = self._ensure_semantic_collection(dim)
                # Remove stale semantic and fallback chunks for this document before upserting
                self.delete_document_vectors(patient_id, document_id)
            else:
                client = self._ensure_fallback_collection()
                selector = self._doc_selector(patient_id, document_id)
                for col in (PATIENT_COLLECTION, PATIENT_FALLBACK_COLLECTION):
                    if client.collection_exists(col):
                        client.delete(collection_name=col, points_selector=selector)

            points = [
                models.PointStruct(
                    id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{patient_id}:{document_id}:{idx}")),
                    vector=vector,
                    payload={
                        "patient_id": patient_id,
                        "document_id": document_id,
                        "file_name": file_name,
                        "chunk_index": idx,
                        "text": chunk,
                        "source_type": "patient_document",
                        "embed_model": settings.ollama_embed_model if target_collection == PATIENT_COLLECTION else "lexical_fallback",
                    },
                )
                for idx, (chunk, vector) in enumerate(zip(chunks, vectors))
            ]
            client.upsert(collection_name=target_collection, points=points)
            return len(points)

    def delete_document_vectors(self, patient_id: str, document_id: str) -> None:
        with _QDRANT_LOCK:
            client = self._get_client()
            selector = self._doc_selector(patient_id, document_id)
            for col in (PATIENT_COLLECTION, PATIENT_FALLBACK_COLLECTION):
                if client.collection_exists(col):
                    client.delete(collection_name=col, points_selector=selector)

    def _query_collection(self, client: QdrantClient, collection_name: str, patient_id: str, vector: List[float], limit: int) -> List[Dict[str, Any]]:
        try:
            with _QDRANT_LOCK:
                if not client.collection_exists(collection_name):
                    return []
                dim = _collection_vector_size(client, collection_name)
                if dim and dim != len(vector):
                    return []
                res = client.query_points(
                    collection_name=collection_name,
                    query=vector,
                    query_filter=models.Filter(
                        must=[models.FieldCondition(key="patient_id", match=models.MatchValue(value=patient_id))]
                    ),
                    limit=limit,
                )
        except Exception as exc:
            logger.warning("Patient RAG query on %s failed: %s", collection_name, exc)
            return []

        return [
            {
                "document_id": item.payload.get("document_id", ""),
                "file_name": item.payload.get("file_name", ""),
                "chunk_index": item.payload.get("chunk_index", 0),
                "text": item.payload.get("text", ""),
                "source_type": "patient_document",
                "embed_model": item.payload.get("embed_model") or (
                    "lexical_fallback" if collection_name == PATIENT_FALLBACK_COLLECTION else settings.ollama_embed_model
                ),
                "score": round(float(item.score or 0.0), 3),
            }
            for item in res.points
        ]

    def search_patient_knowledge(
        self,
        patient_id: str,
        query: str,
        limit: int = 5,
        query_vector: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        if not query or not query.strip():
            return []
        client = self._get_client()
        results: List[Dict[str, Any]] = []
        seen: set[tuple[str, int]] = set()

        try:
            vec = query_vector if query_vector is not None else embed_text(query)
            if client.collection_exists(PATIENT_COLLECTION):
                for item in self._query_collection(client, PATIENT_COLLECTION, patient_id, vec, limit):
                    key = (str(item["document_id"]), int(item["chunk_index"]))
                    if key not in seen:
                        seen.add(key)
                        results.append(item)
        except (AIProviderError, RuntimeError) as exc:
            logger.warning("Ollama embedding query failed (%s); falling back to lexical patient search.", exc)

        if len(results) < limit and client.collection_exists(PATIENT_FALLBACK_COLLECTION):
            hash_vec = self._patient_hash_vector(query)
            for item in self._query_collection(client, PATIENT_FALLBACK_COLLECTION, patient_id, hash_vec, limit):
                key = (str(item["document_id"]), int(item["chunk_index"]))
                if key not in seen:
                    seen.add(key)
                    results.append(item)

        return results[:limit]


# ---------------------------------------------------------------------------
# General medical knowledge RAG service (uses MEDICAL_COLLECTION)
# ---------------------------------------------------------------------------
class MedicalKnowledgeRAG:
    def __init__(self) -> None:
        self._vector_size: Optional[int] = None

    def _get_client(self) -> QdrantClient:
        return _get_shared_qdrant_client()

    def _ensure_collection(self, vector_size: int = DEFAULT_EMBED_DIM) -> QdrantClient:
        with _QDRANT_LOCK:
            client = self._get_client()
            if client.collection_exists(MEDICAL_COLLECTION):
                existing_dim = _collection_vector_size(client, MEDICAL_COLLECTION)
                if existing_dim and existing_dim != vector_size:
                    logger.info(
                        "Migrating %s from %s-dim vectors to %s-dim semantic embeddings.",
                        MEDICAL_COLLECTION,
                        existing_dim,
                        vector_size,
                    )
                    client = _recreate_collection_cleanly(MEDICAL_COLLECTION, vector_size)
            else:
                client.create_collection(
                    collection_name=MEDICAL_COLLECTION,
                    vectors_config=models.VectorParams(
                        size=vector_size,
                        distance=models.Distance.COSINE,
                    ),
                )
            self._vector_size = vector_size
            return client

    def _client_instance(self) -> QdrantClient:
        """Backward-compatible helper returning a ready MEDICAL_COLLECTION client."""
        return self._ensure_collection(self._vector_size or DEFAULT_EMBED_DIM)

    def index_document(self, source_id: str, title: str, text: str, metadata: Optional[Dict[str, Any]] = None) -> int:
        """Ingest a medical knowledge document using `nomic-embed-text:latest`."""
        chunks = chunk_text(text)
        if not chunks:
            self.delete_document(source_id)
            return 0
        vectors = embed_texts(chunks)
        dim = len(vectors[0])
        with _QDRANT_LOCK:
            client = self._ensure_collection(dim)
            self.delete_document(source_id)
            points = []
            for idx, (chunk, vector) in enumerate(zip(chunks, vectors)):
                point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{source_id}:{idx}"))
                payload: Dict[str, Any] = {
                    "source_id": source_id,
                    "title": title,
                    "chunk_index": idx,
                    "text": chunk,
                    "embed_model": settings.ollama_embed_model,
                }
                if metadata:
                    payload.update(metadata)
                points.append(
                    models.PointStruct(
                        id=point_id,
                        vector=vector,
                        payload=payload,
                    )
                )
            client.upsert(collection_name=MEDICAL_COLLECTION, points=points)
            return len(points)

    def delete_document(self, source_id: str) -> None:
        with _QDRANT_LOCK:
            client = self._get_client()
            if not client.collection_exists(MEDICAL_COLLECTION):
                return
            client.delete(
                collection_name=MEDICAL_COLLECTION,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[models.FieldCondition(key="source_id", match=models.MatchValue(value=source_id))]
                    )
                ),
            )

    def set_approval_status(self, source_id: str, approval_status: str) -> None:
        with _QDRANT_LOCK:
            client = self._get_client()
            if not client.collection_exists(MEDICAL_COLLECTION):
                return
            client.set_payload(
                collection_name=MEDICAL_COLLECTION,
                payload={"approval_status": approval_status},
                points=models.Filter(
                    must=[models.FieldCondition(key="source_id", match=models.MatchValue(value=source_id))]
                ),
            )

    def search(
        self,
        query: str,
        limit: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        approved_only: bool = True,
        include_expired: bool = False,
        query_vector: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        if not query or not query.strip():
            return []
        with _QDRANT_LOCK:
            client = self._get_client()
            if not client.collection_exists(MEDICAL_COLLECTION):
                return []
            col_dim = _collection_vector_size(client, MEDICAL_COLLECTION)
        try:
            vector = query_vector if query_vector is not None else embed_text(query)
        except (AIProviderError, RuntimeError) as exc:
            logger.warning("Medical knowledge embedding search failed (%s).", exc)
            return []

        if col_dim and col_dim != len(vector):
            logger.warning(
                "Collection %s vector dimension mismatch (collection=%s, query=%s).",
                MEDICAL_COLLECTION,
                col_dim,
                len(vector),
            )
            return []

        must = []
        if approved_only:
            must.append(models.FieldCondition(key="approval_status", match=models.MatchValue(value="approved")))
        if filters:
            must.extend(models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in filters.items())
        q_filter = models.Filter(must=must) if must else None

        try:
            with _QDRANT_LOCK:
                res = client.query_points(
                    collection_name=MEDICAL_COLLECTION,
                    query=vector,
                    query_filter=q_filter,
                    limit=limit * 2 if approved_only and not include_expired else limit,
                )
        except Exception as exc:
            logger.warning("Medical knowledge Qdrant search failed: %s", exc)
            return []

        today = now_iso()[:10]
        results: List[Dict[str, Any]] = []
        for item in res.points:
            pl = item.payload or {}
            exp = str(pl.get("expiry_date") or "").strip()
            if approved_only and not include_expired and _ISO_DATE_RE.match(exp) and exp[:10] < today:
                continue
            title = str(pl.get("title") or pl.get("source_id") or "")
            results.append(
                {
                    "source_id": pl.get("source_id", ""),
                    "title": title,
                    "file_name": title,
                    "chunk_index": pl.get("chunk_index", 0),
                    "text": pl.get("text", ""),
                    "source_type": "approved_medical_knowledge",
                    "score": round(float(item.score or 0.0), 3),
                    **{k: v for k, v in pl.items() if k not in {"source_id", "title", "chunk_index", "text"}},
                }
            )
            if len(results) >= limit:
                break
        return results

    def answer_query(
        self,
        patient_id: str,
        query: str,
        limit: int = 5,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Combine patient-specific and approved medical knowledge, then ask Qwen via `ai_manager`."""
        from app.ai.prompts.assembler import sanitize_untrusted_text

        q_vec: Optional[List[float]] = None
        if query and query.strip():
            try:
                q_vec = embed_text(query)
            except (AIProviderError, RuntimeError):
                q_vec = None
        patient_chunks = rag_service.search_patient_knowledge(patient_id, query, limit=limit, query_vector=q_vec)
        knowledge_chunks = self.search(query, limit=limit, approved_only=True, query_vector=q_vec)
        merged = merge_rag_chunks(
            patient_chunks,
            knowledge_chunks,
            max_patient=limit,
            max_knowledge=limit,
            min_score=0.45,
            query=query,
        )

        citation_parts = []
        citations: List[Dict[str, Any]] = []
        for c in merged:
            label = sanitize_untrusted_text(_chunk_label(c), 80)
            chunk_idx = int(c.get("chunk_index", 0) or 0)
            clean_text = sanitize_untrusted_text(c.get("text", ""), 420)
            citation_parts.append(f"[{label} #{chunk_idx}] {clean_text}")
            entry: Dict[str, Any] = {
                "file_name": c.get("file_name") or _chunk_label(c),
                "chunk_index": chunk_idx,
                "snippet": str(c.get("text", ""))[:180],
                "score": c.get("score", 0.0),
                "source_type": c.get("source_type", "approved_medical_knowledge"),
            }
            if c.get("source_id"):
                entry["source_id"] = c["source_id"]
                entry["provenance"] = "evidence_supported"
            else:
                entry["document_id"] = c.get("document_id", "")
                entry["provenance"] = "extracted"
            citations.append(entry)

        context = "\n".join(citation_parts) or "No specific knowledge base excerpts matched"
        from app.ai.intelligence import check_multilingual_emergency
        from app.ai.prompts.assembler import instruction_assembler
        from app.services.medical_reference import build_structured_reference_bundle

        emg = check_multilingual_emergency(query, response_language="en")
        intent = classify_query_intent(query)
        ref_bundle = (
            build_structured_reference_bundle(query)
            if intent not in ("greeting", "language_switch", "non_medical")
            else {"text": "", "sources": []}
        )
        for src in ref_bundle["sources"]:
            if not any(c.get("source_id") == src.get("source_id") for c in citations):
                citations.append(src)
        assembled = instruction_assembler.assemble(
            language="en",
            case_context={},
            rag_chunks=merged,
            urgent_red_flag=emg.triggered,
            structured_reference=ref_bundle["text"],
            query_intent=intent,
            missing_patient_record=(intent == "personal_record" and not any(c.get("source_type") == "patient_document" for c in merged)),
        )
        prompt = (
            f"User query: {sanitize_untrusted_text(query, 500)}\n"
            "Answer strictly using the provided context. If the requested fact is not in context, say it was not found."
        )
        resolved_model = ai_manager.resolve_model(model)
        response = ai_manager.chat(
            ChatRequest(
                request_id=str(uuid.uuid4()),
                messages=[ChatMessage(role="user", content=prompt)],
                system_prompt=assembled.combined_system_prompt(),
                model=resolved_model,
                temperature=0.2,
                max_tokens=1024,
            )
        )
        return {
            "answer": response.content,
            "model": response.model,
            "provider": response.provider,
            "embed_model": settings.ollama_embed_model,
            "citations": citations,
            "patient_chunks": patient_chunks,
            "knowledge_chunks": knowledge_chunks,
        }


# Global service instances
rag_service = PatientKnowledgeRAG()
medical_knowledge_rag = MedicalKnowledgeRAG()


def reindex_patient_document_from_db(patient_id: str, document_id: str) -> int:
    """Re-index or delete a single patient document from SQLite into Qdrant."""
    with sqlite_db.connect() as conn:
        row = conn.execute(
            """
            SELECT d.id, d.patient_id, d.file_name, d.category, d.processing_status,
                   COALESCE(e.extracted_text, '') AS extracted_text,
                   COALESCE(e.summary, '') AS summary
            FROM medical_documents d
            LEFT JOIN document_extractions e ON e.document_id = d.id
            WHERE d.id = ? AND d.patient_id = ?
            """,
            (document_id, patient_id),
        ).fetchone()
    if not row or row["processing_status"] == "archived":
        rag_service.delete_document_vectors(patient_id, document_id)
        return 0
    text = build_patient_document_index_text(
        str(row["file_name"] or ""),
        str(row["category"] or ""),
        str(row["extracted_text"] or ""),
        str(row["summary"] or ""),
    )
    return rag_service.index_document(patient_id, document_id, str(row["file_name"] or document_id), text)


def _scroll_keys(client: QdrantClient, collection_name: str, key_fields: tuple[str, str]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    if not client.collection_exists(collection_name):
        return keys
    offset = None
    while True:
        pts, offset = client.scroll(collection_name, limit=100, offset=offset, with_payload=True, with_vectors=False)
        for p in pts:
            pl = p.payload or {}
            keys.add((str(pl.get(key_fields[0], "")), str(pl.get(key_fields[1], ""))))
        if offset is None:
            break
    return keys


def sync_rag_with_sqlite(*, migrate_legacy_patient_vectors: bool = True, prune_archived: bool = True) -> Dict[str, Any]:
    """
    Synchronize SQLite (`medical_documents`, `document_extractions`, `medical_knowledge_sources`)
    with Qdrant collections (`subrosa_patient_knowledge`, `aditya_medical_knowledge`) using `nomic-embed-text:latest`.
    """
    synced_docs = 0
    synced_sources = 0
    migrated = False
    pruned_archived = 0

    with _QDRANT_LOCK:
        client = _get_shared_qdrant_client()

        # 1. Upgrade legacy mismatched collection vector dimensions when Ollama is available
        if migrate_legacy_patient_vectors and client.collection_exists(PATIENT_COLLECTION):
            dim = _collection_vector_size(client, PATIENT_COLLECTION)
            if dim and dim != DEFAULT_EMBED_DIM:
                try:
                    sample_dim = len(embed_text("health check"))
                    rag_service._ensure_semantic_collection(sample_dim)
                    migrated = True
                    client = _get_shared_qdrant_client()
                except Exception as exc:
                    logger.warning("Skipped migrating legacy patient collection (%s).", exc)

        # 2. Gather already-indexed document keys
        semantic_ready = client.collection_exists(PATIENT_COLLECTION) and (
            (_collection_vector_size(client, PATIENT_COLLECTION) or DEFAULT_EMBED_DIM) == DEFAULT_EMBED_DIM
        )
        indexed_doc_ids = _scroll_keys(client, PATIENT_COLLECTION, ("patient_id", "document_id")) if semantic_ready else set()
        fallback_doc_ids = _scroll_keys(client, PATIENT_FALLBACK_COLLECTION, ("patient_id", "document_id"))

        with sqlite_db.connect() as conn:
            if prune_archived:
                archived_rows = conn.execute(
                    "SELECT id, patient_id FROM medical_documents WHERE processing_status = 'archived'"
                ).fetchall()
                for row in archived_rows:
                    key = (str(row["patient_id"]), str(row["id"]))
                    if key in indexed_doc_ids or key in fallback_doc_ids:
                        rag_service.delete_document_vectors(key[0], key[1])
                        pruned_archived += 1

            doc_rows = conn.execute(
                """
                SELECT d.id, d.patient_id, d.file_name, d.category,
                       COALESCE(e.extracted_text, '') AS extracted_text,
                       COALESCE(e.summary, '') AS summary
                FROM medical_documents d
                LEFT JOIN document_extractions e ON e.document_id = d.id
                WHERE d.processing_status != 'archived'
                """
            ).fetchall()

            for row in doc_rows:
                key = (str(row["patient_id"]), str(row["id"]))
                index_text = build_patient_document_index_text(
                    str(row["file_name"] or ""),
                    str(row["category"] or ""),
                    str(row["extracted_text"] or ""),
                    str(row["summary"] or ""),
                )
                if not index_text:
                    continue
                if key not in indexed_doc_ids:
                    try:
                        cnt = rag_service.index_document(
                            str(row["patient_id"]),
                            str(row["id"]),
                            str(row["file_name"]),
                            index_text,
                        )
                        if cnt > 0:
                            synced_docs += 1
                    except Exception as exc:
                        logger.warning("Could not sync patient document %s: %s", row["id"], exc)

            # 3. Reconcile existing Qdrant medical knowledge sources <-> SQLite
            if client.collection_exists(MEDICAL_COLLECTION):
                db_sources = {
                    r["source_id"]: r["approval_status"]
                    for r in conn.execute("SELECT source_id, approval_status FROM medical_knowledge_sources").fetchall()
                }
                by_source: Dict[str, Dict[str, Any]] = {}
                offset = None
                while True:
                    pts, offset = client.scroll(MEDICAL_COLLECTION, limit=100, offset=offset, with_payload=True, with_vectors=False)
                    for p in pts:
                        pl = p.payload or {}
                        sid = str(pl.get("source_id") or "")
                        if not sid:
                            continue
                        entry = by_source.setdefault(sid, {"payload": pl, "count": 0})
                        entry["count"] += 1
                    if offset is None:
                        break

                ts = now_iso()
                for sid, info in by_source.items():
                    pl = info["payload"]
                    q_status = str(pl.get("approval_status") or "")
                    if sid not in db_sources and q_status == "approved":
                        conn.execute(
                            """
                            INSERT INTO medical_knowledge_sources
                            (source_id, title, author_org, source_url, publication_date, last_reviewed_date,
                             version, medical_topic, jurisdiction, evidence_type, approval_status, expiry_date,
                             chunk_count, approved_by_user_id, created_at, updated_at)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """,
                            (
                                sid,
                                str(pl.get("title") or sid),
                                str(pl.get("author_org") or ""),
                                str(pl.get("source_url") or ""),
                                str(pl.get("publication_date") or ""),
                                str(pl.get("last_reviewed_date") or ts[:10]),
                                "1.0",
                                str(pl.get("medical_topic") or "general"),
                                str(pl.get("jurisdiction") or "India"),
                                str(pl.get("evidence_type") or "clinical_guideline"),
                                "approved",
                                str(pl.get("expiry_date") or ""),
                                info["count"],
                                "system_sync",
                                ts,
                                ts,
                            ),
                        )
                        synced_sources += 1
                    elif sid in db_sources and db_sources[sid] != q_status:
                        medical_knowledge_rag.set_approval_status(sid, str(db_sources[sid]))
                        synced_sources += 1

    return {
        "migrated_patient_collection": migrated,
        "synced_patient_documents": synced_docs,
        "synced_knowledge_sources": synced_sources,
        "pruned_archived_documents": pruned_archived,
    }


def get_rag_status() -> Dict[str, Any]:
    """Return live Qdrant collection statistics, embedding model, and SQLite knowledge counts."""
    with _QDRANT_LOCK:
        client = _get_shared_qdrant_client()
        collections: Dict[str, Any] = {}
        for col in (PATIENT_COLLECTION, MEDICAL_COLLECTION, PATIENT_FALLBACK_COLLECTION):
            if client.collection_exists(col):
                try:
                    info = client.get_collection(col)
                    collections[col] = {
                        "exists": True,
                        "points_count": int(info.points_count or 0),
                        "vector_size": getattr(info.config.params.vectors, "size", None),
                    }
                except Exception as exc:
                    collections[col] = {"exists": True, "error": str(exc)}
            else:
                collections[col] = {"exists": False, "points_count": 0, "vector_size": None}

    counts = {"approved": 0, "pending": 0, "rejected": 0}
    try:
        with sqlite_db.connect() as conn:
            for r in conn.execute(
                "SELECT approval_status, COUNT(*) AS cnt FROM medical_knowledge_sources GROUP BY approval_status"
            ).fetchall():
                st = str(r["approval_status"] or "")
                if st in counts:
                    counts[st] = int(r["cnt"] or 0)
    except Exception:
        pass

    return {
        "status": "ready",
        "vector_store": "qdrant_remote" if settings.qdrant_url else "qdrant_local",
        "embed_model": settings.ollama_embed_model,
        "collections": collections,
        "knowledge_sources": counts,
    }
