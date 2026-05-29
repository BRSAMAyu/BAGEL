"""Ollama local model provider — offline-first, zero-cost inference."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage, ModelProvider


class OllamaProvider:
    """Provider for local Ollama models (offline-first)."""

    provider_name = "ollama"

    def __init__(self, default_base_url: str = "http://localhost:11434") -> None:
        self._default_base_url = default_base_url

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        base_url = config.base_url or self._default_base_url
        endpoint = base_url.rstrip("/") + "/api/chat"

        payload = {
            "model": config.model,
            "messages": [m.model_dump(exclude_none=True) for m in messages],
            "stream": False,
            "options": {
                "temperature": config.temperature,
                "top_p": config.top_p,
                "num_predict": config.max_completion_tokens,
            },
        }

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Ollama API request failed (is Ollama running?): {exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise RuntimeError(f"Ollama API request timed out after {config.timeout_seconds}s") from exc

        content = raw.get("message", {}).get("content", "")
        return ChatCompletion(
            content=content,
            raw_response=raw,
            model_id=raw.get("model", config.model),
            usage={
                "prompt_tokens": raw.get("prompt_eval_count", 0),
                "completion_tokens": raw.get("eval_count", 0),
            },
        )
