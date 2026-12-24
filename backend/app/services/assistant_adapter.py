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

DIAGNOSTIC_REFUSAL_KEYWORDS = (
    "diagnose",
    "cancer",
    "do i have",
    "probability",
    "chance of",
    "prescribe",
    "निदान",
    "दवा लिख",
    "నిర్ధారణ",
    "మందులు సూచించ",
)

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
    """Return True when the user is asking about SUB ROSA platform features/safety rather than patient records."""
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

    def _build_citations(self, rag_chunks: List[dict]) -> List[Dict[str, object]]:
        citations: List[Dict[str, object]] = []
        seen: set[tuple[str, str]] = set()
        for c in rag_chunks:
            raw_score = c.get("score")
            if raw_score is not None:
                cutoff = 0.15 if c.get("embed_model") == "lexical_fallback" else 0.45
                try:
                    if float(raw_score) <= cutoff:
                        continue
                except (TypeError, ValueError):
                    pass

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

    def _validate_generated_reply(
        self,
        reply: str,
        language: str,
        citations: List[Dict[str, object]],
        user_message: str,
    ) -> str:
        """Backend post-generation safety check (RAG MODEL.txt §36)."""
        text = (reply or "").strip()
        lower = text.lower()
        unsafe_diagnosis = any(
            phrase in lower
            for phrase in (
                "i diagnose you with",
                "you definitely have ",
                "this confirms you have ",
                "i prescribe you ",
            )
        )
        if unsafe_diagnosis:
            notices = {
                "en": "\n\n(Safety note: I cannot confirm a diagnosis or prescribe medication. Please consult a qualified clinician.)",
                "hi": "\n\n(सुरक्षा सूचना: मैं बीमारी की पुष्टि या दवा नहीं लिख सकता। कृपया डॉक्टर से परामर्श लें।)",
                "te": "\n\n(భద్రతా గమనిక: నేను వ్యాధిని నిర్ధారించలేను లేదా మందులు సూచించలేను. దయచేసి వైద్యుడిని సంప్రదించండి.)",
            }
            text += notices.get(language, notices["en"])

        if (
            not citations
            and not getattr(settings, "chat_only_mode", False)
            and any(k in user_message.lower() for k in ("guideline", "approved treatment", "protocol", "latest treatment", "rare disease"))
        ):
            insufficient = {
                "en": "I could not find sufficient approved sources in the current knowledge base for this specific query, so this is general information only. Please consult a specialist or authoritative guideline.\n\n",
                "hi": "वर्तमान अनुमोदित ज्ञान आधार में इस विषय के लिए पर्याप्त स्रोत नहीं मिले, इसलिए यह केवल सामान्य जानकारी है। कृपया विशेषज्ञ डॉक्टर से सलाह लें।\n\n",
                "te": "ప్రస్తుత ఆమోదించబడిన జ్ఞాన భాండాగారంలో దీనికి తగిన ఆధారాలు లభించలేదు, కాబట్టి ఇది సాధారణ సమాచారం మాత్రమే. దయచేసి నిపుణులను సంప్రదించండి.\n\n",
            }
            text = insufficient.get(language, insufficient["en"]) + text
        return text

    def _build_system_prompt(
        self,
        lang_res: LanguageDetectionResult,
        case_context: dict,
        rag_chunks: List[dict],
        memories: List[dict],
    ) -> str:
        assembled = instruction_assembler.assemble(
            language=lang_res.response_language,
            language_style=lang_res.style,
            voice_mode=False,
            case_context=case_context,
            rag_chunks=rag_chunks,
            memories=memories,
        )
        return assembled.combined_system_prompt()

    def _build_history(self, history: Optional[List[dict]]) -> List[ChatMessage]:
        if not history:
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
                        "file_name": "SUB ROSA About & Safety Centre",
                        "chunk_index": 0,
                        "snippet": doc_summary[:180],
                        "score": 1.0,
                        "provenance": "evidence_supported",
                    }
                ],
            }

        defaults = {
            "en": f"I cannot reach the AI service right now ({reason}), so I cannot generate a full response. Please retry in a moment.",
            "hi": f"मैं अभी AI सेवा से जुड़ नहीं पा रहा हूँ ({reason}), इसलिए पूरा उत्तर तैयार नहीं हो सका। कृपया थोड़ी देर बाद पुनः प्रयास करें।",
            "te": f"ప్రస్తుతం AI సేవ అందుబాటులో లేదు ({reason}), కాబట్టి పూర్తి సమాధానం ఇవ్వలేకపోతున్నాను. దయచేసి కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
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
    ) -> ChatRequest:
        sys_prompt = self._build_system_prompt(lang_res, case_context, rag_chunks or [], memories or [])
        msgs = self._build_history(history)
        msgs.append(ChatMessage(role="user", content=message.strip()))
        resolved_model = ai_manager.resolve_model(model)
        return ChatRequest(
            messages=msgs,
            system_prompt=sys_prompt,
            model=resolved_model,
            temperature=0.2,
            max_tokens=1024,
        )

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
        if is_casual_greeting(text):
            rag_chunks = []
            case_context = {}
            memories = []
        elif is_project_info_query(text):
            rag_chunks = [
                {
                    "source_id": "subrosa-project-docs",
                    "title": "SUB ROSA About & Safety Centre",
                    "author_org": "Team SUB ROSA • MVGR College of Engineering",
                    "approval_status": "approved",
                    "chunk_index": 0,
                    "text": get_project_documentation_summary(),
                    "score": 1.0,
                }
            ]
            case_context = {}
            memories = []
        else:
            rag_chunks = rag_chunks or []
            memories = memories or []

        if any(k in text for k in DIAGNOSTIC_REFUSAL_KEYWORDS) or any(k in text for k in PRIVACY_UNSAFE_KEYWORDS):
            return self._refusal_response(lang_res)

        citations = self._build_citations(rag_chunks)
        req = self.prepare_request(message, lang_res, case_context, rag_chunks, memories, history, model=model)

        try:
            res = ai_manager.chat(req)
            validated_reply = self._validate_generated_reply(
                res.content, lang_res.response_language, citations, message
            )
            return {
                "reply": validated_reply,
                "language": lang_res.response_language,
                "language_meta": self._lang_meta(lang_res),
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
            return self._fallback_response(message, lang_res, case_context, citations, memories, exc.user_message)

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
        if is_casual_greeting(text):
            rag_chunks = []
            case_context = {}
            memories = []
        elif is_project_info_query(text):
            rag_chunks = [
                {
                    "source_id": "subrosa-project-docs",
                    "title": "SUB ROSA About & Safety Centre",
                    "author_org": "Team SUB ROSA • MVGR College of Engineering",
                    "approval_status": "approved",
                    "chunk_index": 0,
                    "text": get_project_documentation_summary(),
                    "score": 1.0,
                }
            ]
            case_context = {}
            memories = []
        else:
            rag_chunks = rag_chunks or []
            memories = memories or []
        if any(k in text for k in DIAGNOSTIC_REFUSAL_KEYWORDS) or any(k in text for k in PRIVACY_UNSAFE_KEYWORDS):
            return None, self._refusal_response(lang_res), [], None

        citations = self._build_citations(rag_chunks)
        req = self.prepare_request(message, lang_res, case_context, rag_chunks, memories, history, model=model)
        return req, None, citations, ai_manager.stream_chat(req)


assistant_adapter = AssistantProviderAdapter()
