"""OpenAI-compatible provider — covers GPT, DeepSeek, and any OpenAI-format API."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage, ModelProvider


class OpenAIProvider:
    """Provider for OpenAI-compatible APIs (GPT, DeepSeek, etc.)."""

    provider_name = "openai"

    def __init__(self, default_base_url: str = "https://api.openai.com/v1") -> None:
        self._default_base_url = default_base_url

    @property
    def capabilities(self) -> dict[str, bool | int | float]:
        return {
            "supports_prefix_caching": False,
            "supports_streaming": True,
            "supports_tools": True,
            "max_context_tokens": 128_000,
            "cost_per_m_input": 2.5,
            "cost_per_m_output": 10.0,
        }

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        api_key = os.environ.get(config.api_key_env) or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing API key: {config.api_key_env} or OPENAI_API_KEY")

        base_url = os.environ.get("OPENAI_BASE_URL") or config.base_url or self._default_base_url
        endpoint = base_url.rstrip("/") + "/chat/completions"

        payload = {
            "model": config.model,
            "messages": [m.model_dump(exclude_none=True) for m in messages],
            "temperature": config.temperature,
            "top_p": config.top_p,
            "max_completion_tokens": config.max_completion_tokens,
            "stream": False,
        }

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"OpenAI API HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"OpenAI API request timed out after {config.timeout_seconds}s") from exc

        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI API returned no choices")

        message = choices[0].get("message", {})
        content = message.get("content", "")
        return ChatCompletion(
            content=content,
            raw_response=raw,
            model_id=raw.get("model", config.model),
            usage=raw.get("usage") or {},
            tool_calls=message.get("tool_calls") or [],
        )

    def chat_with_tools(
        self,
        messages: list[ChatMessage],
        config: ModelRoleConfig,
        tools: list[dict],
    ) -> ChatCompletion:
        api_key = os.environ.get(config.api_key_env) or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing API key: {config.api_key_env} or OPENAI_API_KEY")

        base_url = os.environ.get("OPENAI_BASE_URL") or config.base_url or self._default_base_url
        endpoint = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": config.model,
            "messages": [m.model_dump(exclude_none=True) for m in messages],
            "temperature": config.temperature,
            "top_p": config.top_p,
            "max_completion_tokens": config.max_completion_tokens,
            "stream": False,
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters", {"type": "object", "additionalProperties": True}),
                    },
                }
                for tool in tools
            ],
            "tool_choice": "auto",
        }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"OpenAI API HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"OpenAI API request timed out after {config.timeout_seconds}s") from exc

        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI API returned no choices")
        message = choices[0].get("message", {})
        return ChatCompletion(
            content=message.get("content") or "",
            raw_response=raw,
            model_id=raw.get("model", config.model),
            usage=raw.get("usage") or {},
            tool_calls=message.get("tool_calls") or [],
        )
