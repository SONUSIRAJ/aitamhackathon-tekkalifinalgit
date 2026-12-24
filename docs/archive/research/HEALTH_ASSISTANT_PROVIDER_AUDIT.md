# Health Assistant Provider Audit

**Date:** 2026-12-16

---

## 1. Active Provider & Model Routing

- **Configuration (`backend/app/config.py`):**
  - `cloud_ai_enabled = True`, `groq_enabled = True`, `groq_api_key` configured in `.env`, `groq_model = "openai/gpt-oss-20b"`.
  - `ollama_base_url = "http://localhost:11434"`, `ollama_model = "qwen3.5:latest"`, `ollama_embed_model = "nomic-embed-text:latest"`.
- **Primary Provider (`backend/app/ai/provider_manager.py`):**
  - `_build_primary_provider()` selects `GroqProvider` (`https://api.groq.com/openai/v1`, model `openai/gpt-oss-20b`).
  - `OllamaProvider` (`http://localhost:11434`, model `qwen3.5:latest`) is retained for local fallback and always used for embeddings (`nomic-embed-text:latest`).
- **Status Badge Meaning (`Connected (openai/gpt-oss-20b)`):**
  - Previously, `src/pages/AiAssistantPage.js` displayed `Connected (${s.model})` without identifying whether `s.provider` was Groq (cloud) or Ollama (local), and reported `"Ollama offline"` even when Groq was primary.
  - Now `AIProviderManager.health_status()` exposes `connection_status` (`connected`, `fallback_active`, `degraded`, `unavailable`), `active_provider`, `active_model`, `primary_provider`, `fallback_provider`, and `fallback_available`, and the UI displays `Connected (Groq · openai/gpt-oss-20b)` or `Fallback Active (Local Ollama · qwen3.5:latest)`.

## 2. Root Causes Identified

1. **Blind Fallback & Hidden HTTP 400 Details:**
   - `AIProviderManager.chat()` and `stream_chat()` caught all `Exception`s from `GroqProvider` and blindly fell back to `OllamaProvider` (even on HTTP 400 / 401), while `OllamaProvider._raise_for_http_error()` dropped the server's HTTP 400 error body from `user_message`, and `assistant_adapter._fallback_response()` hardcoded `"Local AI model is temporarily unavailable ({reason})..."` even when Groq was primary.
   - `GroqProvider` also occasionally returned `Empty content after strip_thinking` (`MalformedResponseError`) on non-Latin prompts; `MalformedResponseError` was not in `FALLBACK_ELIGIBLE_ERRORS`.
2. **Saved Conversation History:**
   - Existing threads in `subrosa.db` persisted the earlier `"Local AI model is temporarily unavailable (Local AI server returned HTTP 400.)"` assistant messages until `+ New Chat` is clicked.
3. **Structured Diagnostic Logging Added:**
   - `AIProviderManager._log_provider_error()` now logs `request_id`, `provider`, `model`, `endpoint_type`, `error_category`, `http_status`, `duration_ms`, and `sanitized_detail` without logging API keys or conversation text.
