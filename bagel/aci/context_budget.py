"""Context Budget — real-time context window management.

Tracks how much of the context window is used by each layer:
L1 = persistent project index (symbol table, call graph)
L2 = active task files (current working set)
L3 = compressible conversation history

Provides visibility into remaining capacity so the agent can
prioritize what to keep vs compress.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bagel.utils.token_counter import TokenCounter


@dataclass
class ContextSnapshot:
    total_budget: int = 200_000
    l1_tokens: int = 0
    l2_tokens: int = 0
    l3_tokens: int = 0
    l3_compressed_percent: float = 0.0
    pinned_files: list[str] = field(default_factory=list)

    @property
    def used(self) -> int:
        return self.l1_tokens + self.l2_tokens + self.l3_tokens

    @property
    def remaining(self) -> int:
        return max(0, self.total_budget - self.used)

    @property
    def utilization(self) -> float:
        if self.total_budget == 0:
            return 0.0
        return self.used / self.total_budget

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_budget": self.total_budget,
            "l1_tokens": self.l1_tokens,
            "l2_tokens": self.l2_tokens,
            "l3_tokens": self.l3_tokens,
            "l3_compressed_percent": self.l3_compressed_percent,
            "used": self.used,
            "remaining": self.remaining,
            "utilization": round(self.utilization, 3),
            "pinned_files": self.pinned_files,
        }


class ContextBudget:
    """Real-time context budget manager."""

    def __init__(self, total_budget: int = 200_000) -> None:
        self._total_budget = total_budget
        self._l1_content: str = ""
        self._l2_files: dict[str, str] = {}
        self._l3_content: str = ""
        self._l3_compressed: str = ""
        self._pinned: list[str] = []
        self._counter = TokenCounter()

    def set_l1_index(self, content: str) -> None:
        self._l1_content = content

    def add_l2_file(self, path: str, content: str) -> None:
        self._l2_files[path] = content

    def remove_l2_file(self, path: str) -> None:
        self._l2_files.pop(path, None)

    def set_l3_history(self, content: str, compressed: str = "") -> None:
        self._l3_content = content
        self._l3_compressed = compressed or content

    def pin_file(self, path: str) -> None:
        if path not in self._pinned:
            self._pinned.append(path)

    def unpin_file(self, path: str) -> None:
        self._pinned = [p for p in self._pinned if p != path]

    def snapshot(self) -> ContextSnapshot:
        l1_tokens = self._counter.chars_to_tokens(len(self._l1_content))
        l2_tokens = self._counter.chars_to_tokens(sum(len(v) for v in self._l2_files.values()))
        l3_raw = len(self._l3_content)
        l3_compressed = len(self._l3_compressed)
        l3_tokens = self._counter.chars_to_tokens(l3_compressed)

        compressed_pct = 0.0
        if l3_raw > 0:
            compressed_pct = round((1.0 - l3_compressed / l3_raw) * 100, 1)

        return ContextSnapshot(
            total_budget=self._total_budget,
            l1_tokens=l1_tokens,
            l2_tokens=l2_tokens,
            l3_tokens=l3_tokens,
            l3_compressed_percent=compressed_pct,
            pinned_files=list(self._pinned),
        )

    def should_compress(self) -> bool:
        snap = self.snapshot()
        return snap.utilization > 0.75

    @property
    def total_budget(self) -> int:
        return self._total_budget
