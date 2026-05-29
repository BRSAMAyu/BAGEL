"""Unified token counting for budget enforcement and cost tracking.

Provides a single API for token estimation with graceful degradation:
  1. Provider-reported counts (from API usage fields) — authoritative
  2. tiktoken — model-aware estimation for OpenAI-compatible models
  3. Character ratio fallback — conservative ceil(len / ratio)

All context budget and response accounting should call this abstraction.
"""
from __future__ import annotations

import math
import re
from typing import Any


class TokenCounter:
    """Centralized token counter with layered fallback."""

    # Conservative characters-per-token ratio.
    # 3.5 is reasonable for English/code; we use 3.0 to bias high
    # and avoid underestimating for mixed CJK/code content.
    FALLBACK_CHARS_PER_TOKEN: float = 3.0

    def __init__(self, default_chars_per_token: float | None = None) -> None:
        self._chars_per_token = default_chars_per_token or self.FALLBACK_CHARS_PER_TOKEN
        self._tiktoken_available: bool | None = None
        self._tiktoken_unsupported_prefixes: set[str] = set()

    def count(self, text: str, model_id: str | None = None) -> int:
        """Estimate token count for *text*.

        Tries tiktoken first (if available and model is OpenAI-family),
        then falls back to character ratio.
        """
        if not text:
            return 0

        # Attempt tiktoken for known OpenAI-family models
        if model_id:
            tiktoken_count = self._try_tiktoken(text, model_id)
            if tiktoken_count is not None:
                return tiktoken_count

        return self._char_ratio_count(text)

    def count_messages(self, messages: list[dict[str, Any]], model_id: str | None = None) -> int:
        """Estimate total tokens for a list of chat messages."""
        total = 0
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str):
                total += self.count(content, model_id)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        text = block.get("text", "")
                        if isinstance(text, str):
                            total += self.count(text, model_id)
            # Role overhead ~4 tokens per message
            total += 4
        return total

    def chars_to_tokens(self, char_count: int) -> int:
        """Convert character count to estimated token count."""
        if char_count <= 0:
            return 0
        return math.ceil(char_count / self._chars_per_token)

    def tokens_to_chars(self, token_count: int) -> int:
        """Convert token budget to character budget."""
        return token_count * int(self._chars_per_token)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _char_ratio_count(self, text: str) -> int:
        """Fallback: estimate tokens via character ratio.

        Detects non-ASCII-heavy content and adjusts ratio downward
        (fewer chars per token) to avoid undercounting CJK or symbol-heavy text.
        CJK characters are typically 1-2 tokens each, so ~1.2 chars/token.
        """
        if not text:
            return 0
        non_ascii = sum(1 for c in text if ord(c) > 127)
        ratio = self._chars_per_token
        if non_ascii > len(text) * 0.15:
            # CJK or mixed content: each character costs more tokens
            ratio = 1.2
        return math.ceil(len(text) / ratio)

    def _try_tiktoken(self, text: str, model_id: str) -> int | None:
        """Try tiktoken if available. Returns None if unavailable or not applicable."""
        # Only use tiktoken for OpenAI-family models
        openai_family = {"gpt", "o1", "o3", "o4", "chatgpt", "dall"}
        model_prefix = model_id.split("-")[0].lower() if model_id else ""
        if not any(model_prefix.startswith(f) for f in openai_family):
            return None

        # Check if tiktoken library itself is unavailable
        if self._tiktoken_available is False:
            return None

        try:
            import tiktoken
            enc = tiktoken.encoding_for_model(model_id)
            self._tiktoken_available = True
            return len(enc.encode(text))
        except ImportError:
            # tiktoken not installed — mark globally unavailable
            self._tiktoken_available = False
            return None
        except KeyError:
            # Model not in tiktoken's registry — don't mark global, just skip this model
            return None


# Module-level singleton for convenience
_token_counter = TokenCounter()


def count_tokens(text: str, model_id: str | None = None) -> int:
    """Convenience function using the default TokenCounter."""
    return _token_counter.count(text, model_id)


def chars_to_tokens(char_count: int) -> int:
    """Convenience function for character-to-token conversion."""
    return _token_counter.chars_to_tokens(char_count)


def tokens_to_chars(token_count: int) -> int:
    """Convenience function for token-to-character conversion."""
    return _token_counter.tokens_to_chars(token_count)
