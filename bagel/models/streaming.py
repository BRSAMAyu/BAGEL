"""Streaming support for ModelGateway.

Provides SSE (Server-Sent Events) parsing for OpenAI-compatible providers
and a ``stream()`` method on ModelGateway that yields incremental deltas.

Design influenced by:
  - Claude Code: async generator main loop producing UI events
  - OpenCode: SendMessages + StreamResponse dual paths
  - Codex: Responses stream retry with transport fallback
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Generator

logger = logging.getLogger(__name__)


@dataclass
class StreamDelta:
    """A single incremental chunk from a streaming response."""
    text: str = ""
    thinking: str = ""
    model_id: str = ""
    finish_reason: str = ""
    token_in: int = 0
    token_out: int = 0


def parse_sse_stream(
    raw_stream: Any,
    model_id: str = "",
) -> Generator[StreamDelta, None, None]:
    """Parse an SSE byte stream into StreamDelta objects.

    Handles the OpenAI-compatible SSE format:
      data: {"choices": [{"delta": {"content": "..."}}]}
      data: [DONE]

    Parameters
    ----------
    raw_stream:
        A readable file-like object returning bytes (from urlopen).
    model_id:
        Fallback model ID if not present in the stream.
    """
    text_buffer = ""
    total_tokens = 0

    for raw_line in raw_stream:
        line = raw_line.decode("utf-8", errors="replace").strip() if isinstance(raw_line, bytes) else raw_line.strip()

        if not line:
            continue

        if line.startswith("data: "):
            data = line[6:]
            if data.strip() == "[DONE]":
                if text_buffer:
                    yield StreamDelta(text=text_buffer, model_id=model_id, finish_reason="stop")
                return

            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue

            # Extract model ID from first chunk
            if not model_id:
                model_id = chunk.get("model", "")

            choices = chunk.get("choices", [])
            if not choices:
                continue

            choice = choices[0]
            delta = choice.get("delta", {})
            finish = choice.get("finish_reason", "")

            # Extract content delta
            content = delta.get("content", "")
            reasoning = delta.get("reasoning_content", "")

            # Extract usage if present (some providers include it)
            usage = chunk.get("usage", {})
            token_in = int(usage.get("prompt_tokens", 0))
            token_out = int(usage.get("completion_tokens", 0))

            if content or reasoning:
                total_tokens += 1
                yield StreamDelta(
                    text=content,
                    thinking=reasoning,
                    model_id=model_id,
                    token_in=token_in,
                    token_out=token_out if token_out else total_tokens,
                )

            if finish:
                yield StreamDelta(
                    text="",
                    model_id=model_id,
                    finish_reason=finish,
                    token_in=token_in,
                    token_out=token_out if token_out else total_tokens,
                )


def stream_chat_completion(
    url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout_s: int = 120,
) -> Generator[StreamDelta, None, None]:
    """Open a streaming connection and yield deltas.

    Parameters
    ----------
    url:
        Full endpoint URL (e.g. ``https://api.openai.com/v1/chat/completions``).
    api_key:
        Bearer token for the API.
    payload:
        Request payload. Must have ``"stream": True``.
    timeout_s:
        Connection and read timeout.

    Returns
    -------
    Generator[StreamDelta]
    """
    payload["stream"] = True
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
        method="POST",
    )

    try:
        response = urllib.request.urlopen(request, timeout=timeout_s)
        yield from parse_sse_stream(response, model_id=payload.get("model", ""))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Streaming API HTTP {exc.code}: {body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Streaming connection failed: {exc.reason}") from exc
    except TimeoutError:
        raise RuntimeError(f"Streaming request timed out after {timeout_s}s")


def collect_stream_to_text(deltas: Generator[StreamDelta, None, None]) -> tuple[str, str, StreamDelta]:
    """Collect a stream of deltas into final text + thinking.

    Returns (text, thinking, final_delta).
    """
    full_text = []
    full_thinking = []
    last_delta = StreamDelta()

    for delta in deltas:
        if delta.text:
            full_text.append(delta.text)
        if delta.thinking:
            full_thinking.append(delta.thinking)
        last_delta = delta

    return "".join(full_text), "".join(full_thinking), last_delta
