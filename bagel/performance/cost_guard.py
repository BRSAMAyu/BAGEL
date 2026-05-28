"""Cost Guard — real-time cost monitoring with anomaly detection.

Prevents the #1 financial risk: an agent stuck in a loop burning tokens
at $0.15/minute for hours without the user knowing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CostAction(Enum):
    CONTINUE = "continue"
    WARN = "warn"
    PAUSE = "pause"


@dataclass
class CostReport:
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    by_phase: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_tokens": self.total_tokens,
            "total_cost_usd": self.total_cost_usd,
            "by_model": self.by_model,
            "by_phase": self.by_phase,
        }


class CostGuard:
    """Real-time cost monitoring with per-task, daily, and anomaly limits."""

    def __init__(
        self,
        per_task_limit: float = 5.0,
        daily_limit: float = 50.0,
        anomaly_threshold: float = 3.0,
    ) -> None:
        self.per_task_limit = per_task_limit
        self.daily_limit = daily_limit
        self.anomaly_threshold = anomaly_threshold
        self._task_spend = 0.0
        self._daily_spend = 0.0
        self._task_history: list[float] = []
        self._report = CostReport()

    def record(self, cost_usd: float, tokens: int, model: str, phase: str) -> None:
        self._task_spend += cost_usd
        self._daily_spend += cost_usd
        self._report.total_tokens += tokens
        self._report.total_cost_usd += cost_usd
        self._report.by_model[model] = self._report.by_model.get(model, 0.0) + cost_usd
        self._report.by_phase[phase] = self._report.by_phase.get(phase, 0.0) + cost_usd

    def check(self) -> CostAction:
        if self._task_spend > self.per_task_limit:
            return CostAction.PAUSE
        if self._daily_spend > self.daily_limit:
            return CostAction.PAUSE
        if self._task_history and self._task_history_mean() > 0 and self._task_spend > self.anomaly_threshold * self._task_history_mean():
            return CostAction.WARN
        return CostAction.CONTINUE

    def finish_task(self) -> None:
        self._task_history.append(self._task_spend)
        # Keep last 50 tasks for anomaly detection
        if len(self._task_history) > 50:
            self._task_history = self._task_history[-50:]
        self._task_spend = 0.0

    def reset_daily(self) -> None:
        self._daily_spend = 0.0

    def report(self) -> CostReport:
        return self._report

    def _task_history_mean(self) -> float:
        if not self._task_history:
            return self.per_task_limit
        return sum(self._task_history) / len(self._task_history)
