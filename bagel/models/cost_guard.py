"""Cost Guard for model gateway — per-call, per-phase, per-run budget enforcement.

Tracks costs at three granularity levels and detects spending spikes via a
rolling average over the most recent calls.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class CostAction(Enum):
    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"


class CostExceededError(Exception):
    """Raised when a model call is blocked by CostGuard."""


class CostGuard:
    """Budget-aware gate for model calls.

    Three budget levels:
      - per_call_max_usd: single call must not exceed this
      - per_phase_max_usd: cumulative cost within a phase (e.g. one iteration)
      - per_run_max_usd: cumulative cost for the entire run

    Spike detection:
      - spike_ratio: if a single call costs > spike_ratio * rolling_average,
        emit a WARN
      - spike_window: number of recent calls used for the rolling average
    """

    def __init__(
        self,
        per_call_max_usd: float = 2.0,
        per_phase_max_usd: float = 20.0,
        per_run_max_usd: float = 200.0,
        spike_ratio: float = 3.0,
        spike_window: int = 10,
        min_spike_warn_usd: float = 0.01,
    ) -> None:
        self.per_call_max_usd = per_call_max_usd
        self.per_phase_max_usd = per_phase_max_usd
        self.per_run_max_usd = per_run_max_usd
        self.spike_ratio = spike_ratio
        self.spike_window = spike_window
        self.min_spike_warn_usd = min_spike_warn_usd
        self._phase_spend: float = 0.0
        self._run_spend: float = 0.0
        self._history: deque[float] = deque(maxlen=spike_window)
        self._lock = threading.Lock()

    def check(self, estimated_cost: float) -> CostAction:
        """Check whether a call with *estimated_cost* should proceed.

        Returns ALLOW, WARN, or BLOCK.  WARN means the call is permitted but
        the caller should log a warning.
        """
        with self._lock:
            # Hard blocks first
            if estimated_cost > self.per_call_max_usd:
                return CostAction.BLOCK
            if self._phase_spend + estimated_cost > self.per_phase_max_usd:
                return CostAction.BLOCK
            if self._run_spend + estimated_cost > self.per_run_max_usd:
                return CostAction.BLOCK

            # Spike detection
            if self._history:
                avg = sum(self._history) / len(self._history)
                if (
                    avg > 0
                    and estimated_cost >= self.min_spike_warn_usd
                    and estimated_cost > self.spike_ratio * avg
                ):
                    return CostAction.WARN

            return CostAction.ALLOW

    def record(self, cost: float) -> None:
        """Record the actual cost of a completed call."""
        with self._lock:
            self._history.append(cost)
            self._phase_spend += cost
            self._run_spend += cost

    def reset_phase(self) -> None:
        """Reset the phase-level accumulator (called between iterations)."""
        self._phase_spend = 0.0

    @property
    def phase_spend(self) -> float:
        return self._phase_spend

    @property
    def run_spend(self) -> float:
        return self._run_spend
