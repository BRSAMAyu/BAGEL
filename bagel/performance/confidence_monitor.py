"""Confidence Monitor — pause when agent is uncertain, not when it's confident.

Prevents the worst waste pattern: agent makes 10 low-confidence attempts
burning tokens without making progress. Detects sustained low confidence
and triggers a pause for human intervention.
"""
from __future__ import annotations


class ConfidenceMonitor:
    """Tracks recent confidence values and recommends pausing when uncertain."""

    def __init__(self, threshold: float = 0.3, window: int = 3) -> None:
        self._threshold = threshold
        self._window = window
        self._recent: list[float] = []

    def record(self, confidence: float) -> None:
        self._recent.append(max(0.0, min(1.0, confidence)))
        if len(self._recent) > self._window * 2:
            self._recent = self._recent[-self._window * 2:]

    def should_pause(self) -> bool:
        if len(self._recent) < self._window:
            return False
        recent = self._recent[-self._window:]
        avg = sum(recent) / len(recent)
        return avg < self._threshold

    def average_confidence(self) -> float:
        if not self._recent:
            return 1.0
        return sum(self._recent) / len(self._recent)

    def reset(self) -> None:
        self._recent.clear()
