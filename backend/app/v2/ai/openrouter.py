"""Small, bounded OpenRouter adapter; model text and tool requests are untrusted."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from threading import Lock
from typing import Any

import httpx

logger = logging.getLogger(__name__)

MODEL = "prime-intellect/intellect-4:free"
FALLBACK_MODELS: tuple[str, ...] = (
    "particle-ai/particle-1:free",
    "z-ai/glm-5.3:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3.5-lightning:free",
    "openrouter/free",
)
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MAX_TOKENS = 2000
RATE_LIMIT_COOLDOWN_SECONDS = 60.0

_RATE_LIMIT_LOCK = Lock()
_RATE_LIMIT_UNTIL: dict[str, float] = {}


def clear_rate_limit_cooldowns() -> None:
    """Reset process-wide 429 cooldowns (used by isolated tests)."""
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_UNTIL.clear()


class ProviderUnavailable(Exception):
    """A rate limit, server error, or transport failure permits static fallback."""


class ProviderRejected(Exception):
    """The configured provider or its response is invalid; do not expose details."""


@dataclass(frozen=True)
class ModelToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelReply:
    content: str
    tool_calls: tuple[ModelToolCall, ...]


class OpenRouterClient:
    def __init__(self, api_key: str, client: httpx.Client | None = None,
                 model: str = MODEL,
                 fallback_models: tuple[str, ...] = FALLBACK_MODELS) -> None:
        if not api_key:
            raise ProviderRejected("AI provider is not configured.")
        self._api_key = api_key
        primary = model.strip() or MODEL
        self._models = tuple(dict.fromkeys([primary, *(m.strip() for m in fallback_models if m.strip())]))
        self._rate_limited_models: set[str] = set()
        self._client = client or httpx.Client(timeout=httpx.Timeout(15.0, connect=4.0))
        self._owns_client = client is None

    def __enter__(self) -> OpenRouterClient:
        return self

    def __exit__(self, *_: object) -> None:
        if self._owns_client:
            self._client.close()

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        return self._client.post(
            ENDPOINT,
            headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            json=body,
        )

    @staticmethod
    def _parse_reply(response: httpx.Response) -> ModelReply:
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
            content = message.get("content") or ""
            raw_calls = message.get("tool_calls") or []
            if not isinstance(content, str) or not isinstance(raw_calls, list) or len(raw_calls) > 8:
                raise ValueError
            calls = []
            for item in raw_calls:
                call_id = item["id"]
                function = item["function"]
                name = function["name"]
                arguments = json.loads(function["arguments"])
                if (item.get("type") != "function" or not isinstance(call_id, str)
                        or not 1 <= len(call_id) <= 128 or not isinstance(name, str)
                        or not isinstance(arguments, dict)):
                    raise ValueError
                calls.append(ModelToolCall(call_id, name, arguments))
            return ModelReply(content, tuple(calls))
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise ProviderRejected("AI provider returned an invalid response.") from error

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                 tool_choice: str) -> ModelReply:
        if len(json.dumps(messages, ensure_ascii=False)) > 48_000:
            raise ProviderRejected("AI context exceeds its safe limit.")
        last_unavailable: ProviderUnavailable | None = None
        last_rejected: ProviderRejected | None = None
        now = time.monotonic()
        with _RATE_LIMIT_LOCK:
            cooled = {
                model_id for model_id in self._models
                if _RATE_LIMIT_UNTIL.get(model_id, 0.0) > now
            }
        skip = self._rate_limited_models | cooled
        candidates = [m for m in self._models if m not in skip] or list(self._models)
        for model_id in candidates:
            body: dict[str, Any] = {
                "model": model_id, "messages": messages, "tools": tools,
                "tool_choice": tool_choice,
                "max_tokens": MAX_TOKENS, "temperature": 0, "stream": False,
            }
            try:
                response = self._post(body)
                if response.status_code == 400 and tool_choice != "auto":
                    lower = response.text.lower()
                    if "tool_choice" in lower or "required" in lower:
                        if tool_choice == "none":
                            retry_body = {
                                key: value for key, value in body.items()
                                if key not in ("tools", "tool_choice")
                            }
                            response = self._post(retry_body)
                        else:
                            response = self._post({**body, "tool_choice": "auto"})
            except httpx.TransportError as error:
                logger.warning("openrouter_attempt_failed model=%s reason=transport_error", model_id)
                last_unavailable = ProviderUnavailable("AI provider is temporarily unavailable.")
                last_unavailable.__cause__ = error
                continue
            if response.status_code in (401, 403):
                logger.warning("openrouter_attempt_failed model=%s status=%d reason=auth_rejected",
                               model_id, response.status_code)
                raise ProviderRejected("AI provider rejected the configured API key.")
            if response.status_code == 429 or response.status_code >= 500:
                if response.status_code == 429:
                    self._rate_limited_models.add(model_id)
                    with _RATE_LIMIT_LOCK:
                        _RATE_LIMIT_UNTIL[model_id] = time.monotonic() + RATE_LIMIT_COOLDOWN_SECONDS
                reason = "rate_limit" if response.status_code == 429 else "server_error"
                logger.warning("openrouter_attempt_failed model=%s status=%d reason=%s",
                               model_id, response.status_code, reason)
                last_unavailable = ProviderUnavailable("AI provider is temporarily unavailable.")
                continue
            if response.status_code == 404:
                lower = response.text.lower()
                if "tool" in lower or "no endpoints" in lower:
                    logger.warning("openrouter_attempt_failed model=%s status=404 reason=tool_unsupported", model_id)
                    last_unavailable = ProviderUnavailable("Configured AI model does not currently support tool use.")
                else:
                    logger.warning("openrouter_attempt_failed model=%s status=404 reason=model_not_found", model_id)
                    last_rejected = ProviderRejected("Configured AI model is unavailable on OpenRouter.")
                continue
            if response.status_code >= 400:
                logger.warning("openrouter_attempt_failed model=%s status=%d reason=client_error",
                               model_id, response.status_code)
                last_rejected = ProviderRejected("AI provider rejected the request.")
                continue
            reply = self._parse_reply(response)
            # Reasoning models can occasionally exhaust max_tokens and return an empty message.
            if not reply.content.strip() and not reply.tool_calls:
                logger.warning("openrouter_attempt_failed model=%s status=%d reason=empty_reply",
                               model_id, response.status_code)
                last_unavailable = ProviderUnavailable("AI provider returned an empty response.")
                continue
            return reply
        if last_unavailable is not None:
            raise last_unavailable
        raise last_rejected or ProviderRejected("Configured AI models are unavailable on OpenRouter.")
