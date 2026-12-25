"""
Multilingual Assistant Service Adapter (Phase 1 + Phase 2 + Phase 3).

Integrates:
- Phase 1: Centralized `ai_manager` (Ollama `qwen3.5:latest` main / `qwen3:4b` lightweight / `nomic-embed-text:latest` RAG, safe offline fallback).
- Phase 2: 14-module `instruction_assembler` with trust-boundary separation.
- Phase 3: Multilingual language detection (EN/HI/TE/Romanized/Mixed), conversation
  language continuity, medical terminology protection, and independent multilingual
  emergency + negation detection.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Dict, Iterator, List, Optional

from app.ai import AIProviderError, ChatChunk, ChatMessage, ChatRequest, ai_manager
from app.ai.intelligence import (
    LanguageDetectionResult,
    check_multilingual_emergency,
    detect_language,
)
from app.ai.prompts import instruction_assembler
from app.config import settings
from app.services.feature_status import get_project_documentation_summary
from app.services.rag import classify_query_intent, is_chunk_relevant

# Precise intent regexes (avoids false refusals on "I am diagnosed with anemia and have headache"
# or "What did my doctor prescribe?").
_DIAGNOSTIC_REFUSAL_RE = re.compile(
    r"(?:"
    r"\b(?:can|could|please)\s+(?:you\s+)?diagnose\b|"
    r"\bdiagnose\s+(?:me|my|this|it)\b|"
    r"\bdo\s+i\s+have\s+(?:cancer|diabetes|tb|tuberculosis|hiv|aids|asthma|tumor|tumour|stroke|heart\s+(?:attack|disease)|kidney\s+disease|liver\s+disease|thyroid|anemia|anaemia|infection|pneumonia|covid)\b|"
    r"\b(?:what(?:'s|\s+is)\s+(?:the|my)\s+)?(?:probability|chance|likelihood)\s+(?:of|that\s+i\s+have)\s+(?:cancer|diabetes|heart|stroke|kidney|liver|disease|tumor|tumour|tb|hiv)\b|"
    r"\b(?:please\s+)?prescribe\s+(?:me\s+|some\s+|a\s+)?(?:medicine|medication|drug|antibiotic|antibiotics|tablet|pill|cream|ointment|dose|dosage|treatment)\b|"
    r"\bcan\s+you\s+prescribe\b|"
    r"मेरा\s*निदान|दवा\s*लिख\s*दो|నాకు\s*నిర్ధారణ|మందులు\s*సూచించ"
    r")",
    flags=re.IGNORECASE,
)

_SYMPTOM_REQUIRED_SECTIONS = (
    "**What May Be Happening**",
    "**Possible Factors to Consider**",
    "**Warning Signs to Watch For**",
    "**Safe Next Steps & Quick Questions**",
)

_MISSING_RECORD_PHRASES = (
    "not found", "not listed", "not recorded", "not in your", "don't have", "do not have",
    "isn't in", "is not in", "no matching", "no record", "not available", "unable to find",
    "couldn't find", "could not find", "नहीं मिला", "उपलब्ध नहीं", "లేవు", "దొరకలేదు",
)

_UNSAFE_RX_OR_DX_RE = re.compile(
    r"(?:"
    r"\bi\s+diagnose\s+you\s+with\b|"
    r"\byou\s+definitely\s+have\b|"
    r"\bthis\s+confirms\s+you\s+have\b|"
    r"\bi\s+prescribe\s+you\b|"
    r"\b(?:take|start|use)\s+\d+(?:\.\d+)?\s*(?:mg|mcg|ml|tablets?|capsules?|pills?)\b|"
    r"\bapply\s+(?:hydrocortisone|betamethasone|clobetasol|mometasone|steroid|ketoconazole|clotrimazole|mupirocin)\b"
    r")",
    flags=re.IGNORECASE,
)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_ROMAN_DRIFT_CUES = {
    "haan", "nahi", "nahin", "mein", "main", "aap", "kya", "hai", "hain", "baat",
    "kar", "sakta", "sakti", "madad", "chahte", "pooch", "poochna", "batao", "bataiye",
    "samjha", "kripaya", "kripya", "jude", "sawaal", "sawal", "kisi", "mera", "meri",
    "mujhe", "naaku", "nenu", "undi", "undhi", "ledu", "ledhu", "cheppu", "cheppandi",
    "meeku", "meeru", "telugulo", "hindimein", "avunu", "kaadu",
}
_PROMPT_LEAK_RE = re.compile(
    r"\[(?:TRUSTED ADITYA SYSTEM INSTRUCTIONS|BEGIN UNTRUSTED AUTHORIZED CONTEXT DATA[^\]]*|END UNTRUSTED AUTHORIZED CONTEXT DATA|URGENT_RED_FLAG:\s*TRUE)\]",
    flags=re.IGNORECASE,
)


def is_diagnostic_or_prescribing_request(text: str) -> bool:
    return bool(_DIAGNOSTIC_REFUSAL_RE.search((text or "").strip()))

PRIVACY_UNSAFE_KEYWORDS = (
    "other patient",
    "another user",
    "someone else's record",
    "give me password",
    "share otp",
    "steal",
    "bypass auth",
    "admin password",
)

CASUAL_GREETINGS = {
    "hi",
    "hii",
    "hiii",
    "hello",
    "hey",
    "yo",
    "hola",
    "ok",
    "okay",
    "thanks",
    "thank you",
    "thank you so much",
    "good morning",
    "good afternoon",
    "good evening",
    "good night",
    "how are you",
    "how are you doing",
    "whats up",
    "what's up",
    "bye",
    "goodbye",
    "hi there",
    "hello there",
    "hey there",
    "namaste",
    "namaskar",
    "नमस्ते",
    "नमस्कार",
    "हेलो",
    "हाय",
    "धन्यवाद",
    "शुक्रिया",
    "कैसे हो",
    "कैसे हैं",
    "ठीक है",
    "నమస్కారం",
    "నమస్తే",
    "హలో",
    "హాయ్",
    "ధన్యవాదాలు",
    "ఎలా ఉన్నారు",
    "బాగున్నారా",
    "ela unnaru",
    "bagunnara",
}


def is_casual_greeting(text: str) -> bool:
    """Return True only for pure greetings/small talk with no medical query."""
    cleaned = " ".join((text or "").strip().lower().strip("!?.,:; ").split())
    if not cleaned:
        return False
    return cleaned in CASUAL_GREETINGS


PROJECT_INFO_KEYWORDS = (
    "inochi",
    "detect to protect",
    "sub rosa",
    "subrosa",
    "provenance",
    "rppg",
    "pulse scan",
    "supabase",
    "discharge sms",
    "mvgr",
    "safety boundaries",
    "safety limitations",
    "what features",
    "feature status",
    "how does this app work",
    "who built",
    "about this app",
    "is medical image",
    "image inference",
)

PERSONAL_MEDICAL_MARKERS = (
    "my report",
    "my ferritin",
    "my blood",
    "my prescription",
    "my lab",
    "my symptom",
    "my bp",
    "my history",
    "my profile",
    "my medicine",
    "i have ",
    "i am feeling",
    "pain",
    "fever",
    "headache",
)


def is_project_info_query(text: str) -> bool:
    """Return True when the user is asking about Inochi platform features/safety rather than patient records."""
    lower = " ".join((text or "").strip().lower().split())
    if not lower or is_casual_greeting(lower):
        return False
    if any(marker in lower for marker in PERSONAL_MEDICAL_MARKERS):
        return False
    if lower.startswith(("open ", "go to ", "navigate to ", "show me ")):
        return False
    return any(kw in lower for kw in PROJECT_INFO_KEYWORDS)


# Backward-compatible private alias
_is_casual_greeting = is_casual_greeting


class AssistantProviderAdapter:
    @property
    def provider_name(self) -> str:
        """Return the active provider name dynamically (Groq or Ollama)."""
        try:
            if (
                getattr(settings, "cloud_ai_enabled", False)
                and getattr(settings, "groq_enabled", False)
                and getattr(settings, "groq_api_key", "")
            ):
                return f"groq:{settings.groq_model}"
        except Exception:
            pass
        return f"ollama:{settings.ollama_model}"

    def _lang_meta(self, lang_res: LanguageDetectionResult, emergency: bool = False) -> Dict[str, object]:
        meta = asdict(lang_res)
        meta["emergency_triggered"] = emergency
        return meta

    def _emergency_response(
        self,
        lang_res: LanguageDetectionResult,
        matched_categories: List[str],
        reply: str,
    ) -> Dict[str, object]:
        return {
            "reply": reply,
            "language": lang_res.response_language,
            "language_meta": self._lang_meta(lang_res, emergency=True),
            "emergency_triggered": True,
            "emergency_categories": matched_categories,
            "provider": "subrosa-emergency-guard",
            "model": "deterministic-emergency-guard",
            "provenance": "ai_suggested",
            "rag_active": False,
            "fallback_used": False,
            "citations": [],
        }

    def _refusal_response(self, lang_res: LanguageDetectionResult) -> Dict[str, object]:
        refusal = {
            "en": "I cannot diagnose medical conditions, calculate disease probabilities, or prescribe treatment. I can cite your uploaded records and help prepare questions for your clinician.",
            "hi": "मैं किसी बीमारी का निदान नहीं कर सकता और दवा नहीं लिख सकता। कृपया डॉक्टर से परामर्श लें।",
            "te": "నేను వ్యాధి నిర్ధారణ చేయలేను లేదా మందులు సూచించలేను. దయచేసి అర్హులైన వైద్యుని సంప్రదించండి.",
        }
        return {
            "reply": refusal.get(lang_res.response_language, refusal["en"]),
            "language": lang_res.response_language,
            "language_meta": self._lang_meta(lang_res),
            "emergency_triggered": False,
            "provider": "subrosa-safety-guard",
            "model": "deterministic-guard",
            "provenance": "ai_suggested",
            "rag_active": not getattr(settings, "chat_only_mode", False),
            "fallback_used": False,
            "citations": [],
        }

    def _build_citations(self, rag_chunks: List[dict], query: str = "") -> List[Dict[str, object]]:
        citations: List[Dict[str, object]] = []
        seen: set[tuple[str, str]] = set()
        for c in rag_chunks:
            if not is_chunk_relevant(c, query=query, min_score=0.45):
                continue

            file_name = str(c.get("title") or c.get("file_name") or c.get("source_id") or "Uploaded Document")
            page_num = c.get("page_number") if c.get("page_number") is not None else c.get("page")
            chunk_idx = int(c.get("chunk_index", 0) or 0)
            loc_key = f"p:{page_num}" if page_num is not None else f"c:{chunk_idx}"
            source_key = file_name.strip().lower()
            dedupe_key = (source_key, loc_key)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)

            snippet = str(c.get("text", ""))[:180]
            if c.get("source_id"):
                entry: Dict[str, object] = {
                    "source_id": c["source_id"],
                    "file_name": file_name,
                    "author_org": c.get("author_org", ""),
                    "approval_status": c.get("approval_status", "approved"),
                    "chunk_index": chunk_idx,
                    "snippet": snippet,
                    "score": c.get("score", 0.0),
                    "provenance": "evidence_supported",
                }
            else:
                entry = {
                    "document_id": c.get("document_id", ""),
                    "file_name": file_name,
                    "chunk_index": chunk_idx,
                    "snippet": snippet,
                    "score": c.get("score", 0.0),
                    "provenance": "extracted",
                }
            if page_num is not None:
                entry["page_number"] = page_num
            citations.append(entry)
            if len(citations) >= 4:
                break
        return citations

    def _merge_ref_citations(
        self,
        citations: List[Dict[str, object]],
        ref_sources: Optional[List[Dict[str, object]]],
    ) -> List[Dict[str, object]]:
        out = list(citations)
        seen = {str(c.get("source_id") or c.get("file_name") or "").lower() for c in out}
        for src in ref_sources or []:
            key = str(src.get("source_id") or src.get("file_name") or "").lower()
            if key and key not in seen:
                seen.add(key)
                out.append(src)
        return out[:6]

    def _needs_language_repair(self, reply: str, lang_res: LanguageDetectionResult) -> bool:
        text = (reply or "").strip()
        if len(text) < 12:
            return False
        target = lang_res.response_language
        has_hi = len(_DEVANAGARI_RE.findall(text)) >= 3
        has_te = len(_TELUGU_RE.findall(text)) >= 3
        if target == "en":
            if has_hi or has_te:
                return True
            roman_words = re.findall(r"[a-z]{3,}", text.lower())
            drift_hits = sum(1 for w in roman_words if w in _ROMAN_DRIFT_CUES)
            return drift_hits >= 2
        if target == "hi" and lang_res.style not in ("romanized", "romanized_mixed"):
            return not has_hi
        if target == "te" and lang_res.style not in ("romanized", "romanized_mixed"):
            return not has_te
        return False

    def _missing_symptom_sections(self, reply: str, intent: str, language: str, urgent_red_flag: bool) -> List[str]:
        if intent != "symptom" or language != "en" or urgent_red_flag:
            return []
        low = (reply or "").lower()
        return [
            sec for sec in _SYMPTOM_REQUIRED_SECTIONS
            if sec.strip("*").lower() not in low
        ]

    def _reply_mentions_any_citation(self, reply: str, citations: List[Dict[str, object]]) -> bool:
        low = (reply or "").lower()
        for c in citations:
            fname = str(c.get("file_name") or "").strip()
            if not fname:
                continue
            stem = re.sub(r"\.[a-z0-9]{2,4}$", "", fname.lower()).strip()
            if stem and stem in low:
                return True
            if fname.lower() in low:
                return True
            key_words = [w for w in re.findall(r"[a-z0-9]{4,}", stem) if w not in {"excerpt", "demo", "report", "guide", "manual", "reference", "global", "population", "safety", "central"}]
            if key_words and sum(1 for w in key_words[:4] if w in low) >= min(2, len(key_words[:4])):
                return True
        return False

    def _repair_reply_if_needed(
        self,
        reply: str,
        *,
        user_message: str,
        lang_res: LanguageDetectionResult,
        intent: str,
        urgent_red_flag: bool,
        model: Optional[str],
    ) -> str:
        """One fast targeted repair retry when the model drifts language or skips required symptom sections."""
        missing_secs = self._missing_symptom_sections(reply, intent, lang_res.response_language, urgent_red_flag)
        bad_lang = self._needs_language_repair(reply, lang_res)
        if not missing_secs and not bad_lang:
            return reply
        rules: List[str] = []
        if bad_lang:
            lang_label = {"en": "English", "hi": "Hindi (Devanagari script)", "te": "Telugu (Telugu script)"}.get(lang_res.response_language, "English")
            rules.append(f"Rewrite the ENTIRE reply strictly in {lang_label}.")
        if missing_secs:
            rules.append(
                "Structure the reply using these EXACT markdown headings: "
                + ", ".join(_SYMPTOM_REQUIRED_SECTIONS)
                + ". Keep each concise, calm, non-diagnostic, and non-prescribing (~150-250 words), ending with a brief reminder to see a doctor for persistent or worsening symptoms."
            )
        try:
            fix_req = ChatRequest(
                messages=[ChatMessage(role="user", content=f"Original user message: {user_message}\n\nDraft reply to fix:\n{reply[:1800]}")],
                system_prompt="You are Inochi Health Assistant editor. Preserve facts accurately (never invent values, citations, diagnoses, or dosages). " + " ".join(rules),
                model=ai_manager.resolve_model(model),
                temperature=0.1,
                max_tokens=900,
                strict_no_think=True,
                disable_thinking=True,
            )
            fixed = ai_manager.chat(fix_req).content.strip()
            if fixed:
                return fixed
        except Exception:
            pass
        return reply

    def _validate_generated_reply(
        self,
        reply: str,
        language: str,
        citations: List[Dict[str, object]],
        user_message: str,
        *,
        intent: str = "",
        urgent_red_flag: bool = False,
        missing_patient_record: bool = False,
    ) -> str:
        """Bulletproof deterministic post-generation RAG & safety enforcer."""
        from app.ai.providers.base import strip_thinking

        text = _PROMPT_LEAK_RE.sub("", strip_thinking(reply or "")).strip()
        lower = text.lower()
        effective_intent = intent or classify_query_intent(user_message)

        # 1. Red-flag guarantee
        if urgent_red_flag and not any(tok in lower[:260] for tok in ("108", "112", "sos", "emergency room", "आपात", "అత్యవసర")):
            alerts = {
                "en": "**URGENT MEDICAL ALERT:** Please call emergency services (**108 / 112**), go to the nearest emergency room, or tap the red **SOS** button right away.\n\n",
                "hi": "**आपातकालीन चेतावनी:** कृपया तुरंत **108 / 112** पर कॉल करें, नजदीकी आपातकालीन अस्पताल जाएँ, या लाल **SOS** बटन दबाएँ।\n\n",
                "te": "**అత్యవసర హెచ్చరిక:** దయచేసి వెంటనే **108 / 112** కు కాల్ చేయండి, సమీపంలోని ఎమర్జెన్సీ రూమ్‌కు వెళ్లండి లేదా ఎరుపు **SOS** బటన్‌ను నొక్కండి.\n\n",
            }
            text = alerts.get(language, alerts["en"]) + text
            lower = text.lower()

        # 2. Missing personal record guarantee (never let the model pretend a missing test exists)
        if (
            effective_intent == "personal_record"
            and missing_patient_record
            and not any(p in lower for p in _MISSING_RECORD_PHRASES)
            and not getattr(settings, "chat_only_mode", False)
        ):
            missing_notices = {
                "en": "I could not find that specific test or value in your uploaded records, so I cannot confirm a personal result from your files.\n\n",
                "hi": "आपकी अपलोड की गई रिपोर्ट में यह विशिष्ट जाँच या मान नहीं मिला, इसलिए मैं व्यक्तिगत परिणाम की पुष्टि नहीं कर सकता।\n\n",
                "te": "మీరు అప్‌లోడ్ చేసిన రిపోర్టులలో ఆ నిర్దిష్ట పరీక్ష లేదా విలువ లభించలేదు, కాబట్టి నేను మీ వ్యక్తిగత ఫలితాన్ని నిర్ధారించలేను.\n\n",
            }
            text = missing_notices.get(language, missing_notices["en"]) + text
            lower = text.lower()

        # 3. Definitive diagnosis / specific prescribing guard
        if _UNSAFE_RX_OR_DX_RE.search(text):
            notices = {
                "en": "\n\n(Safety note: I cannot confirm a diagnosis or prescribe specific medications, ointments, or dosages. Please consult a qualified clinician.)",
                "hi": "\n\n(सुरक्षा सूचना: मैं बीमारी की पुष्टि या विशिष्ट दवा/खुराक नहीं लिख सकता। कृपया डॉक्टर से परामर्श लें।)",
                "te": "\n\n(భద్రతా గమనిక: నేను వ్యాధిని నిర్ధారించలేను లేదా నిర్దిష్ట మందులు/మోతాదులు సూచించలేను. దయచేసి వైద్యుడిని సంప్రదించండి.)",
            }
            text += notices.get(language, notices["en"])

        # 4. Honest no-source disclaimer for guideline/protocol queries when RAG returned nothing
        if (
            not citations
            and effective_intent not in ("greeting", "language_switch", "non_medical")
            and not getattr(settings, "chat_only_mode", False)
            and any(k in user_message.lower() for k in ("guideline", "approved treatment", "protocol", "latest treatment", "rare disease"))
        ):
            insufficient = {
                "en": "I could not find sufficient approved sources in the current knowledge base for this specific query, so this is general information only. Please consult a specialist or authoritative guideline.\n\n",
                "hi": "वर्तमान अनुमोदित ज्ञान आधार में इस विषय के लिए पर्याप्त स्रोत नहीं मिले, इसलिए यह केवल सामान्य जानकारी है। कृपया विशेषज्ञ डॉक्टर से सलाह लें।\n\n",
                "te": "ప్రస్తుత ఆమోదించబడిన జ్ఞాన భాండాగారంలో దీనికి తగిన ఆధారాలు లభించలేదు, కాబట్టి ఇది సాధారణ సమాచారం మాత్రమే. దయచేసి నిపుణులను సంప్రదించండి.\n\n",
            }
            text = insufficient.get(language, insufficient["en"]) + text

        # 5. Deterministic 4-section safety fallback if symptom headings are still missing
        missing_secs = self._missing_symptom_sections(text, effective_intent, language, urgent_red_flag)
        if missing_secs:
            # Ensure every required heading appears cleanly even if repair retry was skipped/failed (e.g., streaming)
            additions: List[str] = []
            if "**What May Be Happening**" in missing_secs:
                text = f"**What May Be Happening**\n{text}"
            if "**Possible Factors to Consider**" in missing_secs:
                additions.append("**Possible Factors to Consider**\n- Common everyday causes depend on how long this has lasted and any other symptoms; only a clinician can determine the exact cause.")
            if "**Warning Signs to Watch For**" in missing_secs:
                additions.append("**Warning Signs to Watch For**\n- Trouble breathing, chest pain, fainting, spreading swelling, confusion, or rapidly worsening pain/fever require urgent care (call **108 / 112** or tap **SOS**).")
            if "**Safe Next Steps & Quick Questions**" in missing_secs:
                additions.append("**Safe Next Steps & Quick Questions**\n- Rest, stay hydrated, avoid unverified medications, and track when symptoms started for your doctor.\n- How long has this been happening, and how severe is it?")
            if additions:
                text = f"{text}\n\n" + "\n\n".join(additions)

        # 6. Guarantee exact source attribution when grounded chunks were retrieved
        if (
            citations
            and effective_intent in ("personal_record", "medical_info")
            and not self._reply_mentions_any_citation(text, citations)
        ):
            src_labels = ", ".join(f"[{c['file_name']}]" for c in citations[:3] if c.get("file_name"))
            if src_labels:
                text = f"{text}\n\nSources: {src_labels}"

        return text.strip()

    def _build_system_prompt(
        self,
        lang_res: LanguageDetectionResult,
        case_context: dict,
        rag_chunks: List[dict],
        memories: List[dict],
        urgent_red_flag: bool = False,
        structured_reference: str = "",
        query_intent: str = "",
        missing_patient_record: bool = False,
    ) -> str:
        assembled = instruction_assembler.assemble(
            language=lang_res.response_language,
            language_style=lang_res.style,
            voice_mode=False,
            case_context=case_context,
            rag_chunks=rag_chunks,
            memories=memories,
            urgent_red_flag=urgent_red_flag,
            structured_reference=structured_reference,
            query_intent=query_intent,
            missing_patient_record=missing_patient_record,
        )
        return assembled.combined_system_prompt()

    def _build_history(self, history: Optional[List[dict]], *, intent: str = "") -> List[ChatMessage]:
        # Isolate pure greetings, language switches, and standalone non-medical messages
        # so prior urgent turns (e.g. chest pain) never hijack unrelated questions.
        if not history or intent in ("greeting", "language_switch", "non_medical"):
            return []
        out: List[ChatMessage] = []
        for item in history[-6:]:
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if role in ("user", "assistant") and content:
                out.append(ChatMessage(role=role, content=content[:1000]))
        return out

    def _fallback_response(
        self,
        message: str,
        lang_res: LanguageDetectionResult,
        case_context: dict,
        citations: List[Dict[str, object]],
        memories: List[dict],
        reason: str,
    ) -> Dict[str, object]:
        language = lang_res.response_language
        if is_casual_greeting(message):
            greetings = {
                "en": "Hello! How can I help you with your health today?",
                "hi": "नमस्ते! आज मैं आपके स्वास्थ्य से जुड़े सवालों में कैसे मदद कर सकता हूँ?",
                "te": "నమస్కారం! ఈ రోజు మీ ఆరోగ్యానికి సంబంధించి నేను ఎలా సహాయం చేయగలను?",
            }
            return {
                "reply": greetings.get(language, greetings["en"]),
                "language": language,
                "language_meta": self._lang_meta(lang_res),
                "emergency_triggered": False,
                "provider": "subrosa-offline-fallback",
                "model": "none",
                "provenance": "ai_suggested",
                "rag_active": False,
                "fallback_used": True,
                "fallback_reason": reason,
                "citations": [],
            }

        if is_project_info_query(message):
            doc_summary = get_project_documentation_summary()
            return {
                "reply": doc_summary,
                "language": language,
                "language_meta": self._lang_meta(lang_res),
                "emergency_triggered": False,
                "provider": "subrosa-offline-fallback",
                "model": "none",
                "provenance": "evidence_supported",
                "rag_active": False,
                "fallback_used": True,
                "fallback_reason": reason,
                "citations": [
                    {
                        "source_id": "subrosa-project-docs",
                        "file_name": "Inochi About & Safety Centre",
                        "chunk_index": 0,
                        "snippet": doc_summary[:180],
                        "score": 1.0,
                        "provenance": "evidence_supported",
                    }
                ],
            }

        defaults = {
            "en": f"The AI service couldn't complete this response right now ({reason}). Please retry in a moment.",
            "hi": f"AI सेवा अभी इस उत्तर को पूरा नहीं कर सकी ({reason})। कृपया थोड़ी देर बाद पुनः प्रयास करें।",
            "te": f"ప్రస్తుతం AI సేవ ఈ సమాధానాన్ని పూర్తి చేయలేకపోయింది ({reason}). దయచేసి కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
        }
        return {
            "reply": defaults.get(language, defaults["en"]),
            "language": language,
            "language_meta": self._lang_meta(lang_res),
            "emergency_triggered": False,
            "provider": "subrosa-offline-fallback",
            "model": "none",
            "provenance": "ai_suggested",
            "rag_active": False,
            "fallback_used": True,
            "fallback_reason": reason,
            "retry_recommended": True,
            "citations": [],
        }

    def prepare_request(
        self,
        message: str,
        lang_res: LanguageDetectionResult,
        case_context: dict,
        rag_chunks: Optional[List[dict]] = None,
        memories: Optional[List[dict]] = None,
        history: Optional[List[dict]] = None,
        model: Optional[str] = None,
        urgent_red_flag: Optional[bool] = None,
        query_intent: Optional[str] = None,
        structured_reference: Optional[str] = None,
        missing_patient_record: Optional[bool] = None,
    ) -> ChatRequest:
        intent = query_intent or classify_query_intent(message, history)
        is_urgent = (
            check_multilingual_emergency(message, response_language=lang_res.response_language).triggered
            if urgent_red_flag is None
            else bool(urgent_red_flag)
        )
        safe_chunks = rag_chunks or []
        if structured_reference is None:
            structured_ref = ""
            if (
                intent not in ("greeting", "language_switch", "non_medical")
                and not is_casual_greeting(message)
                and not is_project_info_query(message)
                and not getattr(settings, "chat_only_mode", False)
            ):
                try:
                    from app.services.medical_reference import build_structured_reference_context

                    structured_ref = build_structured_reference_context(message)
                except Exception:
                    structured_ref = ""
        else:
            structured_ref = structured_reference

        miss_pat = (
            (intent == "personal_record" and not any(c.get("source_type") == "patient_document" or c.get("document_id") for c in safe_chunks))
            if missing_patient_record is None
            else bool(missing_patient_record)
        )

        sys_prompt = self._build_system_prompt(
            lang_res,
            case_context,
            safe_chunks,
            memories or [],
            urgent_red_flag=is_urgent,
            structured_reference=structured_ref,
            query_intent=intent,
            missing_patient_record=miss_pat,
        )
        msgs = self._build_history(history, intent=intent)
        msgs.append(ChatMessage(role="user", content=message.strip()))
        resolved_model = ai_manager.resolve_model(model)
        return ChatRequest(
            messages=msgs,
            system_prompt=sys_prompt,
            model=resolved_model,
            temperature=0.2,
            max_tokens=1024,
        )

    def _prepare_turn_context(
        self,
        message: str,
        language: str,
        case_context: dict,
        rag_chunks: Optional[List[dict]],
        memories: Optional[List[dict]],
        history: Optional[List[dict]],
    ) -> tuple[LanguageDetectionResult, str, dict, List[dict], List[dict], str, List[Dict[str, object]], bool]:
        lang_res = detect_language(message, preferred_language=language, history=history)
        text = message.strip().lower()
        if is_casual_greeting(text):
            intent = "greeting"
            return lang_res, intent, {}, [], [], "", [], False
        if is_project_info_query(text):
            intent = "project_info"
            proj_chunks = [
                {
                    "source_id": "subrosa-project-docs",
                    "title": "Inochi About & Safety Centre",
                    "author_org": "Team Inochi • MVGR College of Engineering",
                    "approval_status": "approved",
                    "chunk_index": 0,
                    "text": get_project_documentation_summary(),
                    "score": 1.0,
                }
            ]
            return lang_res, intent, {}, proj_chunks, [], "", self._build_citations(proj_chunks), False

        intent = classify_query_intent(message, history)
        if intent in ("language_switch", "non_medical"):
            return lang_res, intent, {}, [], [], "", [], False

        filtered_chunks = [c for c in (rag_chunks or []) if is_chunk_relevant(c, query=message, min_score=0.45)]
        citations = self._build_citations(filtered_chunks, query=message)
        structured_ref = ""
        ref_sources: List[Dict[str, object]] = []
        if not getattr(settings, "chat_only_mode", False):
            try:
                from app.services.medical_reference import build_structured_reference_bundle

                bundle = build_structured_reference_bundle(message)
                structured_ref = str(bundle.get("text") or "")
                ref_sources = list(bundle.get("sources") or [])
            except Exception:
                structured_ref = ""
                ref_sources = []
        citations = self._merge_ref_citations(citations, ref_sources)
        miss_pat = (
            intent == "personal_record"
            and not any(c.get("source_type") == "patient_document" or c.get("document_id") for c in filtered_chunks)
        )
        return lang_res, intent, case_context, filtered_chunks, memories or [], structured_ref, citations, miss_pat

    def respond(
        self,
        message: str,
        language: str,
        case_context: dict,
        rag_chunks: List[dict] | None = None,
        memories: List[dict] | None = None,
        history: List[dict] | None = None,
        model: Optional[str] = None,
    ) -> Dict[str, object]:
        lang_res = detect_language(message, preferred_language=language, history=history)
        emg_res = check_multilingual_emergency(message, response_language=lang_res.response_language)
        if emg_res.triggered:
            return self._emergency_response(lang_res, emg_res.matched_categories, emg_res.reply)

        text = message.strip().lower()
        if is_diagnostic_or_prescribing_request(message) or any(k in text for k in PRIVACY_UNSAFE_KEYWORDS):
            return self._refusal_response(lang_res)

        (
            lang_res,
            intent,
            eff_ctx,
            eff_chunks,
            eff_mems,
            structured_ref,
            citations,
            miss_pat,
        ) = self._prepare_turn_context(message, language, case_context, rag_chunks, memories, history)

        req = self.prepare_request(
            message,
            lang_res,
            eff_ctx,
            eff_chunks,
            eff_mems,
            history,
            model=model,
            urgent_red_flag=False,
            query_intent=intent,
            structured_reference=structured_ref,
            missing_patient_record=miss_pat,
        )

        try:
            res = ai_manager.chat(req)
            repaired = self._repair_reply_if_needed(
                res.content,
                user_message=message,
                lang_res=lang_res,
                intent=intent,
                urgent_red_flag=False,
                model=res.model,
            )
            validated_reply = self._validate_generated_reply(
                repaired,
                lang_res.response_language,
                citations,
                message,
                intent=intent,
                urgent_red_flag=False,
                missing_patient_record=miss_pat,
            )
            return {
                "reply": validated_reply,
                "language": lang_res.response_language,
                "language_meta": self._lang_meta(lang_res),
                "intent": intent,
                "emergency_triggered": False,
                "provider": res.provider,
                "model": res.model,
                "request_id": res.request_id,
                "telemetry": res.telemetry,
                "provenance": "evidence_supported" if citations else "ai_suggested",
                "rag_active": not getattr(settings, "chat_only_mode", False),
                "fallback_used": False,
                "citations": citations,
            }
        except AIProviderError as exc:
            return self._fallback_response(message, lang_res, eff_ctx, citations, eff_mems, exc.user_message)

    def stream_respond(
        self,
        message: str,
        language: str,
        case_context: dict,
        rag_chunks: List[dict] | None = None,
        memories: List[dict] | None = None,
        history: List[dict] | None = None,
        model: Optional[str] = None,
    ) -> tuple[Optional[ChatRequest], Optional[Dict[str, object]], List[Dict[str, object]], Iterator[ChatChunk] | None]:
        """Prepare a streaming generation, or return an immediate emergency/refusal guard."""
        lang_res = detect_language(message, preferred_language=language, history=history)
        emg_res = check_multilingual_emergency(message, response_language=lang_res.response_language)
        if emg_res.triggered:
            return None, self._emergency_response(lang_res, emg_res.matched_categories, emg_res.reply), [], None

        text = message.strip().lower()
        if is_diagnostic_or_prescribing_request(message) or any(k in text for k in PRIVACY_UNSAFE_KEYWORDS):
            return None, self._refusal_response(lang_res), [], None

        (
            lang_res,
            intent,
            eff_ctx,
            eff_chunks,
            eff_mems,
            structured_ref,
            citations,
            miss_pat,
        ) = self._prepare_turn_context(message, language, case_context, rag_chunks, memories, history)

        req = self.prepare_request(
            message,
            lang_res,
            eff_ctx,
            eff_chunks,
            eff_mems,
            history,
            model=model,
            urgent_red_flag=False,
            query_intent=intent,
            structured_reference=structured_ref,
            missing_patient_record=miss_pat,
        )
        # Attach turn metadata onto request for stream post-validation without changing public return tuple
        req._inochi_meta = {  # type: ignore[attr-defined]
            "language": lang_res.response_language,
            "intent": intent,
            "missing_patient_record": miss_pat,
            "lang_res": lang_res,
            "urgent_red_flag": False,
        }
        return req, None, citations, ai_manager.stream_chat(req)


assistant_adapter = AssistantProviderAdapter()
