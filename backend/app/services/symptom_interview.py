"""
Adaptive Symptom Intelligence Engine (Module D).

Deterministic-first multi-turn clinical interview:
- Assesses emergency red flags & combination red flags BEFORE routine questioning.
- Extracts symptom domain, duration, severity, and negations.
- Asks ONE clear question at a time with conditional branching.
- Persists sessions in SQLite (`symptom_interview_sessions`) across server restarts.
- Integrates authorized Phase 1 medical history & Phase 2 lab history with provenance.
- Supports English, Telugu, and Hindi.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from typing import Any, Dict, List, Optional

from app.ai.intelligence.multilingual_safety import check_multilingual_emergency
from app.db.sqlite_db import now_iso, sqlite_db

SESSION_TTL_SECONDS = 7200  # 2 hours

QUESTION_TREES: Dict[str, List[Dict[str, str]]] = {
    "abdominal_pain": [
        {"key": "location", "en": "Where exactly in your abdomen is the pain (upper, lower, right, left, or all over)?", "hi": "पेट में दर्द ठीक कहाँ है (ऊपरी, निचले, दाएँ, बाएँ, या पूरे पेट में)?", "te": "కడుపులో నొప్పి సరిగ్గా ఎక్కడ ఉంది (పై భాగంలో, కింద, కుడి, ఎడమ, లేదా అంతటా)?"},
        {"key": "duration", "en": "When did this pain start, and is it constant or coming in waves?", "hi": "यह दर्द कब शुरू हुआ, और क्या यह लगातार है या रुक-रुक कर होता है?", "te": "ఈ నొప్పి ఎప్పుడు మొదలైంది, మరియు ఇది నిరంతరంగా ఉందా లేదా వచ్చి పోతోందా?"},
        {"key": "severity", "en": "How severe is the pain (mild, moderate, or severe)?", "hi": "दर्द कितना तेज है (हल्का, मध्यम, या बहुत तेज)?", "te": "నొప్పి ఎంత తీవ్రంగా ఉంది (తక్కువ, మధ్యస్థం, లేదా తీవ్రంగా)?"},
        {"key": "meals", "en": "Does eating food make the pain better or worse?", "hi": "क्या खाना खाने से दर्द बढ़ता है या कम होता है?", "te": "ఆహారం తిన్న తర్వాత నొప్పి పెరుగుతుందా లేదా తగ్గుతుందా?"},
        {"key": "gi_associated", "en": "Are you having nausea, vomiting, diarrhoea, or fever along with the pain?", "hi": "क्या दर्द के साथ मतली, उल्टी, दस्त, या बुखार भी है?", "te": "నొప్పితో పాటు వాంతులు, విరేచనాలు, లేదా జ్వరం ఉన్నాయా?"},
        {"key": "history", "en": "Have you had similar abdominal pain or stomach/gallbladder/kidney issues before?", "hi": "क्या आपको पहले भी ऐसा पेट दर्द या पेट/पित्ताशय/किडनी की समस्या रही है?", "te": "మీకు గతంలో ఇలాంటి కడుపు నొప్పి లేదా జీర్ణ/కిడ్నీ సమస్యలు ఉన్నాయా?"},
    ],
    "fever": [
        {"key": "duration", "en": "How many days have you had the fever, and have you measured the temperature?", "hi": "आपको बुखार कितने दिनों से है, और क्या आपने तापमान मापा है?", "te": "మీకు జ్వరం ఎన్ని రోజులుగా ఉంది, ఉష్ణోగ్రత కొలిచారా?"},
        {"key": "pattern", "en": "Is the fever continuous or does it come with chills or night sweats?", "hi": "क्या बुखार लगातार रहता है या ठंड लगकर/पसीने के साथ आता है?", "te": "జ్వరం నిరంతరంగా ఉందా లేదా చలి/చెమటలతో వస్తోందా?"},
        {"key": "associated", "en": "Do you have cough, body aches, headache, rash, or burning urination?", "hi": "क्या आपको खांसी, शरीर दर्द, सिरदर्द, दाने, या पेशाब में जलन है?", "te": "మీకు దగ్గు, ఒళ్ళు నొప్పులు, తలనొప్పి, దద్దుర్లు, లేదా మూత్రంలో మంట ఉన్నాయా?"},
        {"key": "meds", "en": "Have you taken any medicine for this fever so far?", "hi": "क्या आपने अभी तक इस बुखार के लिए कोई दवा ली है?", "te": "ఈ జ్వరం కోసం ఇప్పటివరకు ఏదైనా మందు వాడారా?"},
    ],
    "headache": [
        {"key": "duration", "en": "When did the headache start, and did it come on suddenly or gradually?", "hi": "सिरदर्द कब शुरू हुआ, और क्या यह अचानक शुरू हुआ या धीरे-धीरे?", "te": "తలనొప్పి ఎప్పుడు మొదలైంది, ఇది అకస్మాత్తుగా వచ్చిందా లేదా నెమ్మదిగా వచ్చిందా?"},
        {"key": "severity", "en": "How severe is it (mild, moderate, or severe), and is it on one side or both sides?", "hi": "दर्द कितना तेज है (हल्का, मध्यम, या तेज), और एक तरफ है या दोनों तरफ?", "te": "నొప్పి ఎంత తీవ్రంగా ఉంది (తక్కువ, మధ్యస్థం, లేదా తీవ్రంగా), ఒక వైపు ఉందా లేదా రెండు వైపులా ఉందా?"},
        {"key": "associated", "en": "Do you have nausea, sensitivity to light, vision changes, neck stiffness, or fever?", "hi": "क्या मतली, रोशनी से परेशानी, नज़र में बदलाव, गर्दन में अकड़न, या बुखार है?", "te": "వాంతులు, వెలుతురుకు ఇబ్బంది, చూపులో మార్పులు, మెడ బిగుతు, లేదా జ్వరం ఉన్నాయా?"},
    ],
    "general": [
        {"key": "symptom", "en": "What is the main symptom bothering you right now, and which part of the body is affected?", "hi": "अभी आपको मुख्य रूप से क्या परेशानी हो रही है और शरीर के किस हिस्से में है?", "te": "ప్రస్తుతం మిమ్మల్ని బాధిస్తున్న ప్రధాన లక్షణం ఏమిటి మరియు శరీరంలోని ఏ భాగంలో ఉంది?"},
        {"key": "duration", "en": "How long has this symptom been present (hours, days, or weeks)?", "hi": "यह समस्या कितने समय से है (घंटे, दिन, या सप्ताह)?", "te": "ఈ లక్షణం ఎన్ని రోజులు లేదా గంటలుగా ఉంది?"},
        {"key": "severity", "en": "Is it mild, moderate, or severe, and is it getting better or worse?", "hi": "यह हल्का, मध्यम, या तेज है, और क्या यह बेहतर हो रहा है या बढ़ रहा है?", "te": "ఇది తక్కువగా, మధ్యస్థంగా, లేదా తీవ్రంగా ఉందా, మెరుగుపడుతోందా లేక పెరుగుతోందా?"},
        {"key": "history", "en": "Do you have any existing medical conditions or take regular medicines?", "hi": "क्या आपको कोई पुरानी बीमारी है या आप नियमित दवाइयाँ लेते हैं?", "te": "మీకు ముందుగా ఏవైనా ఆరోగ్య సమస్యలు ఉన్నాయా లేదా రోజూ మందులు వాడుతున్నారా?"},
    ],
}


def _check_combination_red_flags(combined_text: str, language: str) -> Optional[Dict[str, Any]]:
    low = (combined_text or "").lower()
    combos = [
        (("fever" in low or "జ్వరం" in low or "बुखार" in low) and any(k in low for k in ("stiff neck", "neck stiffness", "confused", "confusion")), "meningitis_or_sepsis_red_flag"),
        (("headache" in low or "తలనొప్పి" in low or "सिर" in low) and any(k in low for k in ("sudden", "thunderclap", "vision", "fainting")), "acute_neuro_red_flag"),
        (("stomach" in low or "abdom" in low or "కడుపు" in low or "पेट" in low) and any(k in low for k in ("pregnan", "faint", "vomiting blood", "blood in stool")), "acute_abdominal_red_flag"),
    ]
    matched = [cat for cond, cat in combos if cond]
    if not matched:
        return None
    replies = {
        "en": "These combined symptoms may indicate a serious or urgent medical condition. Please seek immediate emergency medical evaluation (call 112 in India) or go to the nearest emergency department now.",
        "hi": "ये लक्षण एक साथ किसी गंभीर या आपातकालीन स्थिति का संकेत हो सकते हैं। कृपया तुरंत आपातकालीन चिकित्सा सहायता लें (भारत में 112 पर कॉल करें)।",
        "te": "ఈ లక్షణాలు కలిసి తీవ్రమైన లేదా అత్యవసర పరిస్థితిని సూచించవచ్చు. దయచేసి వెంటనే అత్యవసర వైద్య సహాయం తీసుకోండి (భారతదేశంలో 112కు కాల్ చేయండి).",
    }
    return {"categories": matched, "reply": replies.get(language, replies["en"])}


def classify_symptom_domain(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("stomach", "abdom", "belly", "tummy", "kadupu", "pet ", "पेट", "కడుపు")):
        return "abdominal_pain"
    if any(k in low for k in ("fever", "jwaram", "bukhar", "बुखार", "జ్వరం", "chills")):
        return "fever"
    if any(k in low for k in ("headache", "head pain", "migraine", "thalanoppi", "sir dard", "सिर", "తలనొప్పి")):
        return "headache"
    return "general"


def extract_symptom_signals(text: str) -> Dict[str, Any]:
    low = (text or "").lower()
    dur_match = re.search(r"\b(\d+\s*(?:hour|hours|hr|hrs|day|days|week|weeks|month|months|రోజు|రోజులు|दिन|सप्ताह))\b", low)
    severity = "unknown"
    if any(w in low for w in ("severe", "unbearable", "intense", "worst", "తీవ్ర", "तेज")):
        severity = "severe"
    elif any(w in low for w in ("moderate", "medium", "మధ్యస్థ", "मध्यम")):
        severity = "moderate"
    elif any(w in low for w in ("mild", "slight", "little", "తక్కువ", "हल्का")):
        severity = "mild"

    negated = bool(re.search(r"\b(no|not|without|never|ledu|nahi)\b|లేదు|नहीं", low))
    uncertain = any(w in low for w in ("not sure", "don't know", "unsure", "maybe", "తెలియదు", "पता नहीं"))
    return {
        "duration_mention": dur_match.group(1) if dur_match else "",
        "severity": severity,
        "has_negation": negated,
        "is_uncertain": uncertain,
    }


def _load_patient_context(patient_id: str) -> Dict[str, Any]:
    """Load authorized Phase 1 medical history and Phase 2 recent lab history with provenance."""
    conditions: List[Dict[str, Any]] = []
    medications: List[Dict[str, Any]] = []
    allergies: List[Dict[str, Any]] = []
    recent_labs: List[Dict[str, Any]] = []
    with sqlite_db.connect() as conn:
        for r in conn.execute("SELECT condition_name, clinical_status, source FROM conditions WHERE patient_id = ? LIMIT 10", (patient_id,)):
            conditions.append({"condition": r["condition_name"], "status": r["clinical_status"], "provenance": r["source"]})
        for r in conn.execute("SELECT medication_name, dosage, frequency, status, source FROM medications WHERE patient_id = ? LIMIT 10", (patient_id,)):
            medications.append({"medication": r["medication_name"], "dose": r["dosage"], "frequency": r["frequency"], "provenance": r["source"]})
        for r in conn.execute("SELECT allergen, severity, source FROM allergies WHERE patient_id = ? LIMIT 10", (patient_id,)):
            allergies.append({"allergen": r["allergen"], "severity": r["severity"], "provenance": r["source"]})
        try:
            for r in conn.execute(
                "SELECT normalized_test_name, original_value, original_unit, abnormality_status, collection_date FROM lab_results WHERE patient_id = ? AND validation_status != 'invalid' ORDER BY collection_date DESC, created_at DESC LIMIT 8",
                (patient_id,),
            ):
                recent_labs.append({
                    "test_name": r["normalized_test_name"],
                    "value": r["original_value"],
                    "unit": r["original_unit"],
                    "abnormality": r["abnormality_status"],
                    "collection_date": r["collection_date"],
                    "provenance": "extracted_lab_report",
                })
        except Exception:
            pass
    return {
        "conditions": conditions,
        "medications": medications,
        "allergies": allergies,
        "recent_labs": recent_labs,
    }


class SymptomInterviewService:
    def _save_session(self, session: Dict[str, Any]) -> None:
        ts = now_iso()
        with sqlite_db.connect() as conn:
            conn.execute(
                """
                INSERT INTO symptom_interview_sessions
                (session_id, patient_id, domain, language, initial_text, answered_json, history_json, emergency_triggered, completed, expires_at, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(session_id) DO UPDATE SET
                  answered_json=excluded.answered_json,
                  history_json=excluded.history_json,
                  emergency_triggered=excluded.emergency_triggered,
                  completed=excluded.completed,
                  updated_at=excluded.updated_at
                """,
                (
                    session["session_id"],
                    session["patient_id"],
                    session["domain"],
                    session["language"],
                    session["initial_text"],
                    json.dumps(session["answered"]),
                    json.dumps(session["history"]),
                    int(session["emergency_triggered"]),
                    int(session["completed"]),
                    float(session["expires_at"]),
                    session.get("created_at", ts),
                    ts,
                ),
            )

    def _load_session(self, session_id: str) -> Dict[str, Any]:
        with sqlite_db.connect() as conn:
            row = conn.execute("SELECT * FROM symptom_interview_sessions WHERE session_id = ?", (session_id,)).fetchone()
            if not row:
                raise KeyError("Symptom interview session not found.")
            if time.time() > float(row["expires_at"]):
                conn.execute("DELETE FROM symptom_interview_sessions WHERE session_id = ?", (session_id,))
                raise KeyError("Symptom interview session expired.")
            return {
                "session_id": row["session_id"],
                "patient_id": row["patient_id"],
                "domain": row["domain"],
                "language": row["language"],
                "initial_text": row["initial_text"],
                "answered": json.loads(row["answered_json"] or "{}"),
                "history": json.loads(row["history_json"] or "[]"),
                "emergency_triggered": bool(row["emergency_triggered"]),
                "completed": bool(row["completed"]),
                "expires_at": float(row["expires_at"]),
                "created_at": row["created_at"],
            }

    def get_session_patient_id(self, session_id: str) -> str:
        return str(self._load_session(session_id)["patient_id"])

    def get_session_state(self, session_id: str) -> Dict[str, Any]:
        session = self._load_session(session_id)
        return {
            "session_id": session["session_id"],
            "patient_id": session["patient_id"],
            "domain": session["domain"],
            "language": session["language"],
            "emergency_triggered": session["emergency_triggered"],
            "completed": session["completed"],
            "answered": session["answered"],
            "next_question": None if session["completed"] else self._pick_next_question(session),
            "summary": self._build_summary(session) if session["completed"] else None,
        }

    def start_session(self, patient_id: str, initial_text: str, language: str = "en") -> Dict[str, Any]:
        lang = language if language in ("en", "hi", "te") else "en"
        emg = check_multilingual_emergency(initial_text, response_language=lang)
        combo = None if emg.triggered else _check_combination_red_flags(initial_text, lang)
        sid = f"sym-{secrets.token_hex(6)}"
        domain = classify_symptom_domain(initial_text)
        signals = extract_symptom_signals(initial_text)

        answered: Dict[str, Any] = {}
        if signals["duration_mention"]:
            answered["duration"] = signals["duration_mention"]
        if signals["severity"] != "unknown":
            answered["severity"] = signals["severity"]
        if domain != "general":
            answered["symptom"] = initial_text.strip()

        is_emg = bool(emg.triggered or combo)
        session = {
            "session_id": sid,
            "patient_id": patient_id,
            "domain": domain,
            "language": lang,
            "initial_text": initial_text.strip(),
            "answered": answered,
            "history": [{"role": "patient", "text": initial_text.strip(), "signals": signals}],
            "emergency_triggered": is_emg,
            "completed": is_emg,
            "expires_at": time.time() + SESSION_TTL_SECONDS,
            "created_at": now_iso(),
        }
        self._save_session(session)

        if emg.triggered:
            return {
                "session_id": sid,
                "emergency_triggered": True,
                "emergency_categories": emg.matched_categories,
                "next_question": None,
                "message": emg.reply,
                "completed": True,
            }
        if combo:
            return {
                "session_id": sid,
                "emergency_triggered": True,
                "emergency_categories": combo["categories"],
                "next_question": None,
                "message": combo["reply"],
                "completed": True,
            }

        next_q = self._pick_next_question(session)
        return {
            "session_id": sid,
            "domain": domain,
            "emergency_triggered": False,
            "next_question": next_q,
            "answered_count": len(answered),
            "completed": next_q is None,
        }

    def submit_answer(self, session_id: str, answer_text: str) -> Dict[str, Any]:
        session = self._load_session(session_id)
        lang = session["language"]
        emg = check_multilingual_emergency(answer_text, response_language=lang)
        combined = " ".join(h["text"] for h in session["history"]) + " " + answer_text
        combo = None if emg.triggered else _check_combination_red_flags(combined, lang)
        signals = extract_symptom_signals(answer_text)
        session["history"].append({"role": "patient", "text": answer_text.strip(), "signals": signals})

        if emg.triggered or combo:
            session["emergency_triggered"] = True
            session["completed"] = True
            self._save_session(session)
            return {
                "session_id": session_id,
                "emergency_triggered": True,
                "emergency_categories": emg.matched_categories if emg.triggered else combo["categories"],
                "next_question": None,
                "message": emg.reply if emg.triggered else combo["reply"],
                "completed": True,
            }

        current_q = self._pick_next_question(session)
        contradiction_note = ""
        if current_q:
            key = current_q["key"]
            prev = session["answered"].get(key)
            if prev and prev != answer_text.strip():
                contradiction_note = "Updated previous response while preserving original history."
            session["answered"][key] = answer_text.strip()

        next_q = self._pick_next_question(session)
        if next_q is None:
            session["completed"] = True
        self._save_session(session)

        return {
            "session_id": session_id,
            "domain": session["domain"],
            "emergency_triggered": False,
            "contradiction_note": contradiction_note,
            "next_question": next_q,
            "answered": dict(session["answered"]),
            "completed": session["completed"],
            "summary": self._build_summary(session) if session["completed"] else None,
        }

    def _pick_next_question(self, session: Dict[str, Any]) -> Optional[Dict[str, str]]:
        tree = QUESTION_TREES.get(session["domain"], QUESTION_TREES["general"])
        lang = session["language"]
        for item in tree:
            if item["key"] not in session["answered"]:
                return {"key": item["key"], "question": item.get(lang, item["en"])}
        return None

    def _build_summary(self, session: Dict[str, Any]) -> Dict[str, Any]:
        ctx = _load_patient_context(session["patient_id"])
        tree_keys = {q["key"] for q in QUESTION_TREES.get(session["domain"], QUESTION_TREES["general"])}
        missing = sorted(tree_keys - set(session["answered"].keys()))
        return {
            "patient_reported_symptoms": session["initial_text"],
            "domain": session["domain"],
            "duration": session["answered"].get("duration", "Not specified"),
            "location": session["answered"].get("location", "Not specified"),
            "severity": session["answered"].get("severity", "Not specified"),
            "associated_symptoms": session["answered"].get("associated") or session["answered"].get("gi_associated") or "Not specified",
            "relevant_medical_history": ctx["conditions"] + ctx["medications"] + ctx["allergies"],
            "relevant_lab_history": ctx["recent_labs"],
            "missing_information": missing,
            "warning_signs": "Seek immediate emergency care (112 in India) if chest pain, breathing trouble, fainting, confusion, or severe worsening occurs.",
            "clinical_considerations": "Multiple causes are possible; clinician evaluation is needed to determine the cause.",
            "recommended_next_steps": "Share this structured summary with a qualified clinician.",
            "consultation_guidance": "Routine primary care review unless red-flag symptoms appear.",
            "evidence_references": [],
            "limitations_and_uncertainty": "Patient-reported intake only; not a confirmed diagnosis and does not prescribe medication.",
            "collected_details": dict(session["answered"]),
        }


symptom_interview_service = SymptomInterviewService()
