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
        
        # Check if the model supports prompt caching (all Claude 3/3.5 models on the messages endpoint)
        use_caching = any(
            x in config.model.lower() 
            for x in ["claude-3", "claude-3-5", "claude-3.5", "claude-sonnet", "claude-opus", "claude-haiku"]
        )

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
            if use_caching:
                payload["system"] = [
                    {
                        "type": "text",
                        "text": system_content,
                        "cache_control": {"type": "ephemeral"}
                    }
                ]
            else:
                payload["system"] = system_content

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        if use_caching:
            headers["anthropic-beta"] = "prompt-caching-2024-07-31"

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"Claude API HTTP {exc.code}: {body}") from exc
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
                "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0),
                "cache_read_input_tokens": usage.get("cache_read_input_tokens", 0),
            },
            tool_calls=[b for b in content_blocks if b.get("type") == "tool_use"],
        )

    def chat_with_tools(
        self,
        messages: list[ChatMessage],
        config: ModelRoleConfig,
        tools: list[dict],
    ) -> ChatCompletion:
        api_key = os.environ.get(config.api_key_env) or os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing API key: {config.api_key_env} or ANTHROPIC_API_KEY")

        base_url = config.base_url or "https://api.anthropic.com"
        endpoint = base_url.rstrip("/") + "/v1/messages"
        anthropic_messages = []
        system_content = None
        use_caching = any(
            x in config.model.lower()
            for x in ["claude-3", "claude-3-5", "claude-3.5", "claude-sonnet", "claude-opus", "claude-haiku"]
        )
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
            "tools": [
                {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "input_schema": tool.get("parameters", {"type": "object", "additionalProperties": True}),
                }
                for tool in tools
            ],
        }
        if system_content:
            if use_caching:
                payload["system"] = [
                    {
                        "type": "text",
                        "text": system_content,
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            else:
                payload["system"] = system_content

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        if use_caching:
            headers["anthropic-beta"] = "prompt-caching-2024-07-31"

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:200]
            raise RuntimeError(f"Claude API HTTP {exc.code}: {body}") from exc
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
                "cache_creation_input_tokens": usage.get("cache_creation_input_tokens", 0),
                "cache_read_input_tokens": usage.get("cache_read_input_tokens", 0),
            },
            tool_calls=[b for b in content_blocks if b.get("type") == "tool_use"],
        )
