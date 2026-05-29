"""Failure Mode Detector — detects blind retry loops and switches strategy.

Prevents the #1 anti-pattern in coding agents: changing one line, running tests,
still failing, changing another line, still failing, burning tokens with zero progress.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class FailureAction(Enum):
    CONTINUE = "continue"
    SWITCH_STRATEGY = "switch_strategy"
    REQUEST_HINT = "request_hint"
    PAUSE_AND_REPORT = "pause_and_report"


@dataclass
class FailureAnalysis:
    action: FailureAction
    reason: str
    pattern: str
    consecutive_failures: int
    recommendation: str


class FailureModeDetector:
    """Detects when an agent is stuck in a blind retry loop.

    Strategies:
    - Same root cause 3+ times → SWITCH_STRATEGY (try a completely different approach)
    - Same file edited 3+ times → REQUEST_HINT (ask user for guidance)
    - Confidence below threshold → PAUSE_AND_REPORT (let user decide)
    """

    def __init__(
        self,
        max_same_cause: int = 3,
        max_same_file: int = 3,
        confidence_threshold: float = 0.3,
        window_size: int = 5,
    ) -> None:
        self._max_same_cause = max_same_cause
        self._max_same_file = max_same_file
        self._confidence_threshold = confidence_threshold
        self._window_size = window_size
        self._recent_errors: list[dict[str, Any]] = []

    def record_failure(self, error_summary: str, file_edited: str | None = None, confidence: float = 0.5) -> None:
        self._recent_errors.append({
            "summary": error_summary,
            "file": file_edited,
            "confidence": confidence,
        })
        # Keep only recent window
        if len(self._recent_errors) > self._window_size * 2:
            self._recent_errors = self._recent_errors[-self._window_size:]

    def check(self) -> FailureAnalysis:
        if len(self._recent_errors) < 2:
            return FailureAnalysis(
                action=FailureAction.CONTINUE,
                reason="Not enough failure data",
                pattern="none",
                consecutive_failures=len(self._recent_errors),
                recommendation="Continue execution",
            )

        recent = self._recent_errors[-self._window_size:]
        consecutive = len(recent)

        # Check: same root cause (similar error messages)
        summaries = [e["summary"] for e in recent]
        if self._same_cause_count(summaries) >= self._max_same_cause:
            return FailureAnalysis(
                action=FailureAction.SWITCH_STRATEGY,
                reason=f"Same error pattern repeated {self._max_same_cause}+ times",
                pattern="same_root_cause",
                consecutive_failures=consecutive,
                recommendation="Try a fundamentally different approach — the current strategy is not working",
            )

        # Check: same file edited repeatedly
        files = [e["file"] for e in recent if e.get("file")]
        if files and self._same_file_count(files) >= self._max_same_file:
            return FailureAnalysis(
                action=FailureAction.REQUEST_HINT,
                reason=f"Same file edited {self._max_same_file}+ times without success",
                pattern="same_file_loop",
                consecutive_failures=consecutive,
                recommendation="Request user guidance — the agent may be missing context about this file",
            )

        # Check: confidence below threshold
        confidences = [e["confidence"] for e in recent[-3:]]
        if len(confidences) >= 3:
            avg_conf = sum(confidences) / len(confidences)
            if avg_conf < self._confidence_threshold:
                return FailureAnalysis(
                    action=FailureAction.PAUSE_AND_REPORT,
                    reason=f"Average confidence {avg_conf:.2f} below threshold {self._confidence_threshold}",
                    pattern="low_confidence",
                    consecutive_failures=consecutive,
                    recommendation="Pause and report to user — agent is uncertain about the approach",
                )

        return FailureAnalysis(
            action=FailureAction.CONTINUE,
            reason="No failure pattern detected",
            pattern="none",
            consecutive_failures=consecutive,
            recommendation="Continue execution",
        )

    def reset(self) -> None:
        self._recent_errors.clear()

    def _same_cause_count(self, summaries: list[str]) -> int:
        if not summaries:
            return 0
        # Check if the last N summaries share common tokens
        last = summaries[-1].lower()
        count = 0
        for s in summaries[-self._max_same_cause:]:
            s_lower = s.lower()
            # Share at least 40% of words → similar cause
            words_last = set(last.split())
            words_s = set(s_lower.split())
            if not words_last:
                continue
            overlap = len(words_last & words_s) / len(words_last)
            if overlap >= 0.4:
                count += 1
        return count

    def _same_file_count(self, files: list[str]) -> int:
        if not files:
            return 0
        last = files[-1]
        return sum(1 for f in files if f == last)
