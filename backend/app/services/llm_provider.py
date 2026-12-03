"""
LLM Provider Architecture for AgentOps — Abyssal Intelligence.

Defines:
- BaseLLMProvider abstract interface
- Structured request/response/usage models
- Sanitized provider exception hierarchy
- OpenAIProvider implementation using environment credentials
"""

from abc import ABC, abstractmethod
import json
import logging
import socket
import time
from typing import List, Optional
import urllib.error
import urllib.request
from pydantic import BaseModel, Field

from app.config import settings

logger = logging.getLogger("agentops.services.llm_provider")


class LLMProviderError(Exception):
    """Base exception for LLM provider failures."""
    pass


class LLMMissingCredentialsError(LLMProviderError):
    """Raised when required LLM API credentials are missing."""
    pass


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM provider request times out."""
    pass


class LLMRateLimitError(LLMProviderError):
    """Raised when an LLM provider rate limit is exceeded."""
    pass


class LLMInvalidResponseError(LLMProviderError):
    """Raised when an LLM provider returns an unexpected or malformed response."""
    pass


class LLMMessage(BaseModel):
    role: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class LLMRequest(BaseModel):
    messages: List[LLMMessage] = Field(..., min_length=1)
    model: Optional[str] = None
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=1, le=128000)
    timeout_seconds: Optional[float] = Field(default=None, gt=0.0)


class LLMTokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    provider: str
    model: str
    content: str
    usage: Optional[LLMTokenUsage] = None
    latency_ms: float


class BaseLLMProvider(ABC):
    """Abstract base class for extensible LLM provider integrations."""

    provider_name: str = "base"

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse:
        """Send messages to the LLM provider and return a structured LLMResponse."""
        raise NotImplementedError


class OpenAIProvider(BaseLLMProvider):
    """
    OpenAI Chat Completions provider using standard-library HTTP requests
    and environment-configured credentials.
    """

    provider_name: str = "openai"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ):
        self._api_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        self._base_url = (base_url or settings.OPENAI_BASE_URL).rstrip("/")
        self._default_model = default_model or settings.LLM_DEFAULT_MODEL
        self._timeout_seconds = timeout_seconds or settings.LLM_REQUEST_TIMEOUT_SECONDS

    def generate(self, request: LLMRequest) -> LLMResponse:
        if not self._api_key or not self._api_key.strip():
            raise LLMMissingCredentialsError(
                "LLM API credentials are not configured for provider 'openai'."
            )

        model = request.model or self._default_model
        timeout = request.timeout_seconds or self._timeout_seconds
        url = f"{self._base_url}/chat/completions"

        payload = {
            "model": model,
            "messages": [msg.model_dump() for msg in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        body = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(
            url=url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key.strip()}",
            },
        )

        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            status_code = exc.code
            logger.warning("OpenAI provider HTTP error: status=%s", status_code)
            if status_code == 429:
                raise LLMRateLimitError("LLM provider rate limit exceeded.") from exc
            if status_code in (401, 403):
                raise LLMProviderError("LLM provider authentication failed.") from exc
            raise LLMProviderError(f"LLM provider request failed with status {status_code}.") from exc
        except (TimeoutError, socket.timeout) as exc:
            logger.warning("OpenAI provider request timed out after %.2fs", timeout)
            raise LLMTimeoutError("LLM provider request timed out.") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                logger.warning("OpenAI provider request timed out after %.2fs", timeout)
                raise LLMTimeoutError("LLM provider request timed out.") from exc
            logger.warning("OpenAI provider connection error.")
            raise LLMProviderError("Failed to connect to LLM provider.") from exc

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        try:
            data = json.loads(raw_body)
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise ValueError("Missing choices in response")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if not isinstance(content, str):
                raise ValueError("Missing message content in response")
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            logger.warning("OpenAI provider returned invalid JSON/response structure.")
            raise LLMInvalidResponseError("LLM provider returned an invalid response.") from exc

        usage_data = data.get("usage")
        usage: Optional[LLMTokenUsage] = None
        if isinstance(usage_data, dict):
            usage = LLMTokenUsage(
                prompt_tokens=int(usage_data.get("prompt_tokens", 0) or 0),
                completion_tokens=int(usage_data.get("completion_tokens", 0) or 0),
                total_tokens=int(usage_data.get("total_tokens", 0) or 0),
            )

        return LLMResponse(
            provider=self.provider_name,
            model=str(data.get("model") or model),
            content=content,
            usage=usage,
            latency_ms=latency_ms,
        )
