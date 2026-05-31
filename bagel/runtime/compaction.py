"""Multi-level context compaction for long-running sessions.

Implements the 5-level compression strategy from the execution plan (§6.3):

1. Tool output trim: large outputs -> hash + summary + file refs
2. History snip: remove low-value noise, keep user constraints/decisions
3. Microcompact: summarize high-frequency tool calls (TODO)
4. FIG frontier collapse: compress stable belief/action/feedback subgraphs (TODO)
5. MPD state compact: compress long-range vision/milestone state (TODO)
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from bagel.schemas.base import StrictBaseModel

# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------

# Regex matching user constraints that must survive history snipping.
_CONSTRAINT_PATTERN = re.compile(
    r"IMPORTANT|MUST|DO NOT|NEVER|ALWAYS|CRITICAL|REQUIRED|MANDATORY",
    re.IGNORECASE,
)

# Maximum character length for a tool-result payload before trimming kicks in.
_TOOL_OUTPUT_MAX_CHARS = 2000

# Number of leading/trailing characters to keep from a trimmed tool output.
_TOOL_OUTPUT_KEEP_CHARS = 200


class CompactionResult(StrictBaseModel):
    """Statistics returned after a compaction pass."""

    original_tokens: int
    compacted_tokens: int
    compression_ratio: float
    levels_applied: list[str]
    preserved_items: list[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token for English/code text."""
    return max(1, len(text) // 4)


def _estimate_messages_tokens(messages: list[dict]) -> int:
    """Sum token estimates across all message content fields."""
    total = 0
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, str):
            total += _estimate_tokens(content)
        elif isinstance(content, list):
            # multimodal content blocks
            for block in content:
                if isinstance(block, dict):
                    text = block.get("text", "")
                    if text:
                        total += _estimate_tokens(text)
    return total


def _is_constraint_message(msg: dict) -> bool:
    """Return True if the message contains user constraints that must be kept."""
    content = msg.get("content", "")
    if isinstance(content, str):
        return bool(_CONSTRAINT_PATTERN.search(content))
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict):
                text = block.get("text", "")
                if text and _CONSTRAINT_PATTERN.search(text):
                    return True
    return False


# ---------------------------------------------------------------------------
# Compaction levels
# ---------------------------------------------------------------------------


def _trim_tool_outputs(messages: list[dict]) -> list[dict]:
    """Level 1: replace large tool-result payloads with a compact summary.

    For any ``role == "tool"`` message whose content exceeds
    ``_TOOL_OUTPUT_MAX_CHARS``, the content is replaced with:
      <hash> | <first 200 chars> ... <last 200 chars> | <line_count> lines
    """
    compacted: list[dict] = []
    for msg in messages:
        content = msg.get("content", "")
        role = msg.get("role", "")

        if role == "tool" and isinstance(content, str) and len(content) > _TOOL_OUTPUT_MAX_CHARS:
            content_hash = hashlib.sha256(content.encode()).hexdigest()[:12]
            line_count = content.count("\n") + 1
            head = content[:_TOOL_OUTPUT_KEEP_CHARS]
            tail = content[-_TOOL_OUTPUT_KEEP_CHARS:]
            trimmed = f"<compact {content_hash}> {head}\n  ... [{line_count} lines omitted] ...\n  {tail}"
            compacted.append({**msg, "content": trimmed})
        else:
            compacted.append(msg)
    return compacted


def _snip_history(messages: list[dict], keep_last_n: int = 3) -> list[dict]:
    """Level 2: remove low-value noise from the middle of the conversation.

    Preservation rules:
      - First message (system prompt) is always kept.
      - Last *keep_last_n* complete turns are always kept.
      - Any message containing constraint keywords (IMPORTANT, MUST, DO NOT, etc.)
        is preserved regardless of position.
      - Everything else in the middle is replaced with a single placeholder:
        ``[N prior turns compacted]``
    """
    if len(messages) <= keep_last_n + 1:
        # Not enough messages to warrant snipping.
        return messages

    # Identify indices that must be preserved.
    always_keep: set[int] = set()
    always_keep.add(0)  # system prompt

    # Keep last N turns.  A "turn" here is approximated as a user message and
    # any immediately following assistant/tool messages before the next user
    # message.  We work backwards from the end.
    user_msg_indices = [
        i for i, m in enumerate(messages) if m.get("role") == "user"
    ]
    # Take the last N user messages and everything after them.
    tail_user_indices = user_msg_indices[-keep_last_n:] if len(user_msg_indices) >= keep_last_n else user_msg_indices
    for idx in tail_user_indices:
        always_keep.add(idx)

    # Also mark all messages from the first tail user message to the end.
    if tail_user_indices:
        for i in range(tail_user_indices[0], len(messages)):
            always_keep.add(i)

    # Preserve constraint-bearing messages.
    for i, msg in enumerate(messages):
        if _is_constraint_message(msg):
            always_keep.add(i)

    # Build compacted message list.
    result: list[dict] = []
    compacted_count = 0
    for i, msg in enumerate(messages):
        if i in always_keep:
            if compacted_count > 0:
                result.append({
                    "role": "system",
                    "content": f"[{compacted_count} prior turns compacted]",
                })
                compacted_count = 0
            result.append(msg)
        else:
            compacted_count += 1

    # Trailing compacted block (shouldn't happen given tail logic, but safety).
    if compacted_count > 0:
        result.append({
            "role": "system",
            "content": f"[{compacted_count} prior turns compacted]",
        })

    return result


# ---------------------------------------------------------------------------
# Main compactor
# ---------------------------------------------------------------------------


class ContextCompactor:
    """Applies multi-level context compaction to a message list.

    Levels 3-5 are stubbed as TODO and will pass through unchanged.
    """

    def compact(
        self,
        messages: list[dict],
        fig: Any | None = None,
        max_tokens: int = 100_000,
    ) -> tuple[list[dict], CompactionResult]:
        """Run compaction levels until the token budget is satisfied.

        Parameters
        ----------
        messages:
            The conversation messages in the standard ``role``/``content`` format.
        fig:
            Optional FIG store for levels 4-5 (unused for now).
        max_tokens:
            Target maximum token count.  Compaction stops early if the budget
            is already satisfied.

        Returns
        -------
        A tuple of (compacted_messages, CompactionResult).
        """
        original_tokens = _estimate_messages_tokens(messages)
        levels_applied: list[str] = []
        preserved_items: list[str] = []

        current = list(messages)  # shallow copy

        # --- Level 1: Tool output trim ---
        current = _trim_tool_outputs(current)
        levels_applied.append("tool_output_trim")

        tokens_after_l1 = _estimate_messages_tokens(current)
        if tokens_after_l1 <= max_tokens:
            ratio = tokens_after_l1 / max(1, original_tokens)
            return current, CompactionResult(
                original_tokens=original_tokens,
                compacted_tokens=tokens_after_l1,
                compression_ratio=ratio,
                levels_applied=levels_applied,
                preserved_items=preserved_items,
            )

        # --- Level 2: History snip ---
        current = _snip_history(current)
        levels_applied.append("history_snip")
        preserved_items.append("system_prompt")
        preserved_items.append("last_3_turns")
        preserved_items.append("constraint_messages")

        tokens_after_l2 = _estimate_messages_tokens(current)
        if tokens_after_l2 <= max_tokens:
            ratio = tokens_after_l2 / max(1, original_tokens)
            return current, CompactionResult(
                original_tokens=original_tokens,
                compacted_tokens=tokens_after_l2,
                compression_ratio=ratio,
                levels_applied=levels_applied,
                preserved_items=preserved_items,
            )

        # --- Level 3: Microcompact (TODO) ---
        # TODO: Summarize high-frequency tool call sequences.

        # --- Level 4: FIG frontier collapse (TODO) ---
        # TODO: Compress stable belief/action/feedback subgraphs.

        # --- Level 5: MPD state compact (TODO) ---
        # TODO: Compress long-range vision/milestone state.

        final_tokens = _estimate_messages_tokens(current)
        ratio = final_tokens / max(1, original_tokens)
        return current, CompactionResult(
            original_tokens=original_tokens,
            compacted_tokens=final_tokens,
            compression_ratio=ratio,
            levels_applied=levels_applied,
            preserved_items=preserved_items,
        )
