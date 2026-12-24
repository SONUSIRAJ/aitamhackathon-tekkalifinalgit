# Health Assistant Bug Fix Report

**Date:** 2026-12-16

---

## 1. Problems Resolved

1. **Provider Routing, Error Classification & Status Accuracy:**
   - Added typed error subclasses in `backend/app/ai/providers/base.py`: `AuthenticationError` (401, subclass of `ProviderUnavailableError`), `RateLimitError` (429), and `InvalidRequestError` (400), each carrying `http_status`.
   - Updated `groq_provider.py` and `ollama_provider.py` to raise typed errors and retry once without `"think"` if Ollama returns HTTP 400 mentioning `"think"`.
   - Updated `provider_manager.py` to fall back from Groq to Ollama only on `FALLBACK_ELIGIBLE_ERRORS` (`ProviderUnavailableError`, `GenerationTimeoutError`, `RateLimitError`, `ModelUnavailableError`, `MalformedResponseError`), never masking `InvalidRequestError` (400) or `AuthenticationError` (401).
   - Updated `AiAssistantPage.js` to render `connection_status`, `active_provider`, and `active_model`.

2. **Greeting Intent Routing Before RAG:**
   - Added `is_casual_greeting()` in `backend/app/services/assistant_adapter.py` supporting English, Hindi, and Telugu greetings/small talk while keeping medical questions containing greetings (e.g. `"hi, I have chest pain"`) routed to full medical RAG.
   - Wired `is_casual_greeting(payload.message)` into `backend/app/routers/api.py` (`/assistant/query` and `/assistant/stream`) before `_load_workspace_payload`, `rag_service.search_patient_knowledge`, `medical_knowledge_rag.search`, and `list_memories`.

3. **RAG Citation Deduplication & Clean Offline Fallback:**
   - Updated `assistant_adapter._build_citations()` to filter low-relevance noise (`score <= 0.05` when numeric), deduplicate by `(file_name, page_or_chunk)`, and preserve `page_number` when available.
   - Updated `AiAssistantPage.js` to deduplicate citations in UI rendering and display `Source: <file> · Page <n>` (or `(#<chunk>)`).
   - Updated `assistant_adapter._fallback_response()` so unavailable providers return a natural greeting for greetings and an honest retryable connection message without exposing record counts or unrelated citations for medical questions.

## 2. Modified Files

- `backend/app/ai/providers/base.py`
- `backend/app/ai/providers/groq_provider.py`
- `backend/app/ai/providers/ollama_provider.py`
- `backend/app/ai/provider_manager.py`
- `backend/app/services/assistant_adapter.py`
- `backend/app/routers/api.py`
- `src/pages/AiAssistantPage.js`
- `tests/test_health_assistant_repairs.py` (new)
