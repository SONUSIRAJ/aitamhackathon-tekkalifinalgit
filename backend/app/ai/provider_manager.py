"""
Centralized AI Provider Manager (Phase 1+).

All LLM and embedding requests in ADITYA pass through `ai_manager`.
Tracks active requests for cooperative cancellation and exposes localhost health diagnostics
without leaking secrets or Ollama admin endpoints.

Provider selection (in priority order):
  1. Groq   — only if cloud_ai_enabled=True AND groq_enabled=True AND GROQ_API_KEY is set
  2. Ollama — local qwen3.5:latest (main), qwen3:4b (lightweight), nomic-embed-text:latest (embeddings)
  3. Offline fallback — handled by assistant_adapter for graceful degradation

Embeddings always use Ollama (Groq has no embeddings endpoint).
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Iterator, List, Optional

from app.ai.providers.base import (
    AIProvider,
    AIProviderError,
    AuthenticationError,
    CancellationToken,
    ChatChunk,
    ChatRequest,
    ChatResponse,
    GenerationCancelledError,
    GenerationTimeoutError,
    InvalidRequestError,
    MalformedResponseError,
    ModelUnavailableError,
    ProviderUnavailableError,
    RateLimitError,
)
from app.ai.providers.cloud_provider_disabled import DisabledCloudProvider
from app.ai.providers.groq_provider import GroqProvider
from app.ai.providers.ollama_provider import OllamaProvider

logger = logging.getLogger("subrosa.ai.manager")

FALLBACK_ELIGIBLE_ERRORS = (
    ProviderUnavailableError,
    GenerationTimeoutError,
    RateLimitError,
    ModelUnavailableError,
    MalformedResponseError,
)


def _sanitize_detail(detail: str, max_len: int = 200) -> str:
    text = (detail or "").replace("\n", " ").strip()
    return text[:max_len]


def _build_primary_provider() -> AIProvider:
    """Auto-select the best available provider based on explicit opt-in configuration."""
    try:
        from app.config import settings
        if (
            getattr(settings, "cloud_ai_enabled", False)
            and getattr(settings, "groq_enabled", False)
            and getattr(settings, "groq_api_key", "")
        ):
            logger.info("Primary AI provider: Groq (%s)", settings.groq_model)
            return GroqProvider()
    except Exception as exc:
        logger.warning("Could not initialise Groq provider: %s — falling back to Ollama", exc)
    logger.info("Primary AI provider: Ollama (local)")
    return OllamaProvider()


class AIProviderManager:
    def __init__(self, primary: Optional[AIProvider] = None) -> None:
        self._primary: AIProvider = primary or _build_primary_provider()
        self._ollama: OllamaProvider = OllamaProvider()  # always used for embeddings
        self._cloud_guard = DisabledCloudProvider()
        self._lock = threading.Lock()
        self._active_tokens: Dict[str, CancellationToken] = {}
        self._last_error: Optional[str] = None
        self._last_telemetry: Dict[str, Any] = {}
        self._last_fallback_active: bool = False
        self._active_serving_provider: str = getattr(self._primary, "name", "unknown")

    def _log_provider_error(
        self,
        *,
        request_id: str,
        provider: str,
        model: str,
        endpoint_type: str,
        exc: Exception,
        duration_ms: float,
    ) -> None:
        err_cat = getattr(exc, "code", type(exc).__name__)
        http_status = getattr(exc, "http_status", None)
        detail = _sanitize_detail(getattr(exc, "detail", "") or getattr(exc, "user_message", str(exc)))
        logger.warning(
            "AI provider error req=%s provider=%s model=%s endpoint=%s category=%s http_status=%s duration_ms=%.1f detail=%s",
            request_id,
            provider,
            model,
            endpoint_type,
            err_cat,
            http_status,
            duration_ms,
            detail,
        )

    def resolve_model(self, model: Optional[str]) -> Optional[str]:
        """Resolve tier aliases ('main', 'light', 'lightweight', 'vision') to configured model IDs."""
        raw = (model or "").strip()
        if not raw:
            return None
        low = raw.lower()
        try:
            from app.config import settings
            if low in {"main", "default"}:
                return settings.ollama_model
            if low in {"light", "lightweight", "fast"}:
                return getattr(settings, "ollama_light_model", "qwen3:4b")
            if low == "vision":
                return getattr(settings, "ollama_vision_model", "") or settings.ollama_model
        except Exception:
            pass
        return raw

    def set_primary_provider(self, provider: AIProvider) -> None:
        """Allow explicit dependency injection for unit tests."""
        with self._lock:
            self._primary = provider

    def register_request(self, request: ChatRequest) -> CancellationToken:
        token = request.cancel_token or CancellationToken()
        request.cancel_token = token
        with self._lock:
            self._active_tokens[request.request_id] = token
        return token

    def unregister_request(self, request_id: str) -> None:
        with self._lock:
            self._active_tokens.pop(request_id, None)

    def cancel_request(self, request_id: str) -> bool:
        with self._lock:
            token = self._active_tokens.get(request_id)
        if not token:
            return False
        token.cancel()
        logger.info("Cancelled AI request id=%s", request_id)
        return True

    def list_active_requests(self) -> List[str]:
        with self._lock:
            return list(self._active_tokens.keys())

    def chat(self, request: ChatRequest) -> ChatResponse:
        import time

        self.register_request(request)
        t0 = time.perf_counter()
        primary_name = getattr(self._primary, "name", "unknown")
        primary_model = str(request.model or getattr(self._primary, "_model", None) or getattr(self._primary, "default_model", "unknown"))
        try:
            try:
                resp = self._primary.chat(request)
                self._last_fallback_active = False
                self._active_serving_provider = primary_name
            except (GenerationCancelledError, InvalidRequestError, AuthenticationError) as primary_exc:
                if isinstance(primary_exc, GenerationCancelledError):
                    raise
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                self._last_fallback_active = False
                raise
            except FALLBACK_ELIGIBLE_ERRORS as primary_exc:
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                if isinstance(self._primary, GroqProvider):
                    logger.warning(
                        "Primary provider %s eligible for fallback (%s) — falling back to Ollama",
                        primary_name,
                        getattr(primary_exc, "code", type(primary_exc).__name__),
                    )
                    fallback_req = ChatRequest(
                        messages=request.messages,
                        system_prompt=request.system_prompt,
                        model=None,
                        temperature=request.temperature,
                        max_tokens=request.max_tokens,
                        timeout_seconds=request.timeout_seconds,
                        cancel_token=request.cancel_token,
                        request_id=request.request_id,
                    )
                    resp = self._ollama.chat(fallback_req)
                    self._last_fallback_active = True
                    self._active_serving_provider = self._ollama.name
                else:
                    raise
            except AIProviderError as primary_exc:
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                self._last_fallback_active = False
                raise
            self._last_error = None
            self._last_telemetry = resp.telemetry
            logger.info(
                "AI chat ok req=%s provider=%s model=%s tokens=%s ms=%s",
                resp.request_id,
                resp.provider,
                resp.model,
                resp.telemetry.get("eval_count"),
                resp.telemetry.get("total_duration_ms"),
            )
            return resp
        except GenerationCancelledError as exc:
            self._last_error = exc.user_message
            raise
        except Exception as exc:
            self._last_error = getattr(exc, "user_message", str(exc))
            if not isinstance(exc, AIProviderError):
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="chat",
                    exc=exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
            raise
        finally:
            self.unregister_request(request.request_id)

    def stream_chat(self, request: ChatRequest) -> Iterator[ChatChunk]:
        import time

        self.register_request(request)
        t0 = time.perf_counter()
        primary_name = getattr(self._primary, "name", "unknown")
        primary_model = str(request.model or getattr(self._primary, "_model", None) or getattr(self._primary, "default_model", "unknown"))
        try:
            try:
                for chunk in self._primary.stream_chat(request):
                    if chunk.done and chunk.telemetry:
                        self._last_error = None
                        self._last_telemetry = chunk.telemetry
                    yield chunk
                self._last_fallback_active = False
                self._active_serving_provider = primary_name
                return
            except (GenerationCancelledError, InvalidRequestError, AuthenticationError) as primary_exc:
                if isinstance(primary_exc, GenerationCancelledError):
                    raise
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="stream_chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                self._last_fallback_active = False
                raise
            except FALLBACK_ELIGIBLE_ERRORS as primary_exc:
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="stream_chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                if isinstance(self._primary, GroqProvider):
                    logger.warning(
                        "Primary stream %s eligible for fallback (%s) — falling back to Ollama",
                        primary_name,
                        getattr(primary_exc, "code", type(primary_exc).__name__),
                    )
                    fallback_req = ChatRequest(
                        messages=request.messages,
                        system_prompt=request.system_prompt,
                        model=None,
                        temperature=request.temperature,
                        max_tokens=request.max_tokens,
                        timeout_seconds=request.timeout_seconds,
                        cancel_token=request.cancel_token,
                        request_id=request.request_id,
                    )
                    for chunk in self._ollama.stream_chat(fallback_req):
                        if chunk.done and chunk.telemetry:
                            self._last_error = None
                            self._last_telemetry = chunk.telemetry
                        yield chunk
                    self._last_fallback_active = True
                    self._active_serving_provider = self._ollama.name
                    return
                raise
            except AIProviderError as primary_exc:
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="stream_chat",
                    exc=primary_exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
                self._last_fallback_active = False
                raise
        except GenerationCancelledError as exc:
            self._last_error = exc.user_message
            raise
        except Exception as exc:
            self._last_error = getattr(exc, "user_message", str(exc))
            if not isinstance(exc, AIProviderError):
                self._log_provider_error(
                    request_id=request.request_id,
                    provider=primary_name,
                    model=primary_model,
                    endpoint_type="stream_chat",
                    exc=exc,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                )
            raise
        finally:
            self.unregister_request(request.request_id)

    def embed(self, texts: List[str], model: Optional[str] = None) -> List[List[float]]:
        # Embeddings always use local Ollama regardless of primary provider
        # (Groq has no embeddings endpoint; local embeddings stay private).
        return self._ollama.embed(texts, model=model)

    def health_status(self) -> Dict[str, Any]:
        primary_status = self._primary.health_check()
        cloud_status = self._cloud_guard.health_check()
        try:
            from app.config import settings
            if getattr(settings, "cloud_ai_enabled", False) and isinstance(self._primary, GroqProvider):
                cloud_status = {
                    "provider": self._primary.name,
                    "status": primary_status.get("status", "unknown"),
                    "reachable": bool(primary_status.get("reachable")),
                    "model": primary_status.get("model"),
                }
        except Exception:
            pass

        health: Dict[str, Any] = {
            **primary_status,
            "cloud_provider": cloud_status,
            "active_requests": len(self.list_active_requests()),
            "last_telemetry": self._last_telemetry,
            "last_error": self._last_error,
        }
        # Preserve Ollama embedding and local model visibility even when Groq is primary.
        ollama_health = primary_status
        if not isinstance(self._primary, OllamaProvider):
            ollama_health = self._ollama.health_check()
            health["ollama_embeddings"] = ollama_health
            health["embed_model"] = ollama_health.get("embed_model")
            health["embed_model_available"] = bool(ollama_health.get("embed_model_available", False))
            health["light_model"] = ollama_health.get("light_model")
            health["light_model_available"] = bool(ollama_health.get("light_model_available", False))
            health["vision_model"] = ollama_health.get("vision_model")
            health["vision_model_available"] = bool(ollama_health.get("vision_model_available", False))
            if "models" in ollama_health:
                health["models"] = ollama_health["models"]

        primary_ready = bool(primary_status.get("reachable") and primary_status.get("model_available"))
        ollama_ready = bool(ollama_health.get("reachable") and ollama_health.get("model_available"))
        primary_name = getattr(self._primary, "name", "unknown")

        if primary_ready and not self._last_fallback_active:
            connection_status = "connected"
            active_provider = primary_name
            active_model = primary_status.get("model")
        elif not primary_ready and not isinstance(self._primary, OllamaProvider) and ollama_ready:
            connection_status = "fallback_active"
            active_provider = self._ollama.name
            active_model = ollama_health.get("model")
        elif self._last_fallback_active and ollama_ready:
            connection_status = "fallback_active"
            active_provider = self._ollama.name
            active_model = ollama_health.get("model")
        elif primary_status.get("reachable") or ollama_health.get("reachable"):
            connection_status = "degraded"
            active_provider = primary_name if primary_status.get("reachable") else self._ollama.name
            active_model = primary_status.get("model") if primary_status.get("reachable") else ollama_health.get("model")
        else:
            connection_status = "unavailable"
            active_provider = "offline"
            active_model = None

        health["connection_status"] = connection_status
        health["primary_provider"] = primary_name
        health["active_provider"] = active_provider
        health["active_model"] = active_model
        health["fallback_provider"] = self._ollama.name if not isinstance(self._primary, OllamaProvider) else None
        health["fallback_available"] = ollama_ready if not isinstance(self._primary, OllamaProvider) else False
        return health


ai_manager = AIProviderManager()
