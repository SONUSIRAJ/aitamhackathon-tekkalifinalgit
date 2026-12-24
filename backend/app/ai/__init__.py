"""
Centralized AI Provider & Intelligence Package for ADITYA / SUB ROSA.

All model requests flow through `ai_manager` in `provider_manager.py`.
"""

from app.ai.provider_manager import AIProviderManager, ai_manager
from app.ai.providers.base import (
    AIProviderError,
    AuthenticationError,
    ChatChunk,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    GenerationCancelledError,
    GenerationTimeoutError,
    InvalidRequestError,
    MalformedResponseError,
    ModelUnavailableError,
    ProviderUnavailableError,
    RateLimitError,
    strip_thinking,
)

__all__ = [
    "AIProviderError",
    "AIProviderManager",
    "AuthenticationError",
    "ChatChunk",
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "GenerationCancelledError",
    "GenerationTimeoutError",
    "InvalidRequestError",
    "MalformedResponseError",
    "ModelUnavailableError",
    "ProviderUnavailableError",
    "RateLimitError",
    "ai_manager",
    "strip_thinking",
]
