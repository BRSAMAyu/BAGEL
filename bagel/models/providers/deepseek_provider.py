"""DeepSeek provider — OpenAI-compatible API at https://api.deepseek.com."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage


class DeepSeekProvider:
    """DeepSeek API provider using OpenAI-compatible chat completions.

    Models:
      - deepseek-v4-flash: Fast, cost-effective (replaces deepseek-chat)
      - deepseek-v4-pro: High-quality reasoning model
      - deepseek-chat: Alias for deepseek-v4-flash (deprecated 2026/07/24)
      - deepseek-reasoner: Alias for deepseek-v4-pro thinking mode (deprecated 2026/07/24)
    """

    provider_name = "deepseek"
    BASE_URL = "https://api.deepseek.com"

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        api_key = os.environ.get(config.api_key_env) or os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing DeepSeek API key: {config.api_key_env} or DEEPSEEK_API_KEY")

        base_url = (config.base_url or self.BASE_URL).rstrip("/")
        endpoint = base_url + "/chat/completions"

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
            raise RuntimeError(f"DeepSeek API HTTP {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"DeepSeek API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"DeepSeek API request timed out after {config.timeout_seconds}s") from exc

        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("DeepSeek API returned no choices")

        message = choices[0].get("message", {})
        content = message.get("content", "")
        # Extract reasoning content if present (deepseek-v4-pro thinking mode)
        if not content and message.get("reasoning_content"):
            content = message.get("reasoning_content", "")
        return ChatCompletion(
            content=content,
            raw_response=raw,
            model_id=raw.get("model", config.model),
            usage=raw.get("usage") or {},
        )
