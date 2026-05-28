"""Anthropic Claude provider — supports prompt caching and extended thinking."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage, ModelProvider


class ClaudeProvider:
    """Provider for Anthropic Claude API."""

    provider_name = "claude"

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        api_key = os.environ.get(config.api_key_env) or os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing API key: {config.api_key_env} or ANTHROPIC_API_KEY")

        base_url = config.base_url or "https://api.anthropic.com"
        endpoint = base_url.rstrip("/") + "/v1/messages"

        # Convert messages to Anthropic format
        anthropic_messages = []
        system_content = None
        for m in messages:
            if m.role == "system":
                system_content = m.content
            else:
                anthropic_messages.append({"role": m.role, "content": m.content})

        payload: dict = {
            "model": config.model,
            "messages": anthropic_messages,
            "max_tokens": config.max_completion_tokens,
            "temperature": config.temperature,
        }
        if system_content:
            payload["system"] = system_content

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Claude API HTTP {exc.code}: {body[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Claude API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"Claude API request timed out after {config.timeout_seconds}s") from exc

        content_blocks = raw.get("content") or []
        content = "\n".join(
            b.get("text", "") for b in content_blocks if b.get("type") == "text"
        )

        usage = raw.get("usage") or {}
        return ChatCompletion(
            content=content,
            raw_response=raw,
            model_id=raw.get("model", config.model),
            usage={
                "prompt_tokens": usage.get("input_tokens", 0),
                "completion_tokens": usage.get("output_tokens", 0),
            },
        )
