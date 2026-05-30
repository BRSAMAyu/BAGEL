"""Anti-Drift Protocol — detect and correct Genesis mission drift.

Drift occurs when the agent's output diverges from the original vision
constitution. This module provides:
1. Drift detection: compare current state against constitution
2. Drift scoring: quantify severity of drift
3. Correction suggestions: recommend realignment actions
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DriftSignal:
    category: str       # "scope", "direction", "quality", "budget", "tempo"
    severity: str       # "low", "medium", "high", "critical"
    description: str
    evidence: str
    correction: str


@dataclass
class DriftReport:
    signals: list[DriftSignal] = field(default_factory=list)
    overall_score: float = 0.0  # 0.0 = no drift, 1.0 = maximum drift

    @property
    def has_drift(self) -> bool:
        return self.overall_score > 0.3

    @property
    def critical_signals(self) -> list[DriftSignal]:
        return [s for s in self.signals if s.severity in ("high", "critical")]


@dataclass(frozen=True)
class DriftEnforcementResult:
    halted: bool
    rolled_back: bool
    checkpoint: str | None
    alert: str
    report: DriftReport


class AntiDriftProtocol:
    """Detect and correct mission drift against the vision constitution."""

    SEVERITY_WEIGHTS = {"low": 0.1, "medium": 0.25, "high": 0.5, "critical": 0.8}
    DRIFT_THRESHOLD = 0.3

    def __init__(
        self,
        constitution: dict[str, Any] | None = None,
        completion_horizon: dict[str, Any] | None = None,
    ) -> None:
        self.constitution = constitution or {}
        self.completion_horizon = completion_horizon or {}
        self._history: list[DriftReport] = []

    def check_drift(
        self,
        current_state: dict[str, Any],
        phase_results: list[dict[str, Any]] | None = None,
    ) -> DriftReport:
        """Analyze current state for drift signals.

        Parameters
        ----------
        current_state : dict
            Current state snapshot with keys:
            - files_modified: list[str]
            - decisions_made: list[str]
            - budget_used: float
            - budget_total: float
            - phase: str
            - elapsed_hours: float
        phase_results : list, optional
            Results from completed phases.
        """
        signals: list[DriftSignal] = []

        # 1. Scope drift — modified files outside target scope
        signals.extend(self._check_scope_drift(current_state))

        # 2. Direction drift — decisions violating forbidden directions
        signals.extend(self._check_direction_drift(current_state))

        # 3. Budget drift — spending too fast or too slow
        signals.extend(self._check_budget_drift(current_state))

        # 4. Tempo drift — taking too long per phase
        signals.extend(self._check_tempo_drift(current_state))

        # 5. Quality drift — shortcuts that violate must_include
        if phase_results:
            signals.extend(self._check_quality_drift(current_state, phase_results))

        # Compute overall score
        if signals:
            max_severity = max(self.SEVERITY_WEIGHTS.get(s.severity, 0.1) for s in signals)
            count_factor = min(1.0, len(signals) / 5.0)
            overall_score = max_severity * (0.7 + 0.3 * count_factor)
        else:
            overall_score = 0.0

        report = DriftReport(signals=signals, overall_score=overall_score)
        self._history.append(report)
        return report

    def _check_scope_drift(self, state: dict[str, Any]) -> list[DriftSignal]:
        """Check if modifications are within declared scope."""
        signals: list[DriftSignal] = []
        files_modified = state.get("files_modified", [])
        explicitly_excludes = self.completion_horizon.get("explicitly_excludes", [])
        must_include = self.completion_horizon.get("must_include", [])

        for pattern in explicitly_excludes:
            for f in files_modified:
                if pattern in f:
                    signals.append(DriftSignal(
                        category="scope",
                        severity="high",
                        description=f"Modified file in excluded scope: {f}",
                        evidence=f"File {f} matches excluded pattern '{pattern}'",
                        correction=f"Revert changes to {f} or update constitution",
                    ))

        return signals

    def _check_direction_drift(self, state: dict[str, Any]) -> list[DriftSignal]:
        """Check if decisions violate forbidden directions."""
        signals: list[DriftSignal] = []
        decisions = state.get("decisions_made", [])
        forbidden = self.constitution.get("forbidden_directions", [])

        for direction in forbidden:
            for decision in decisions:
                if direction.lower() in decision.lower():
                    signals.append(DriftSignal(
                        category="direction",
                        severity="critical",
                        description=f"Decision violates forbidden direction: {direction}",
                        evidence=f"Decision '{decision}' matches forbidden '{direction}'",
                        correction=f"Revert or modify decision to avoid '{direction}'",
                    ))

        return signals

    def _check_budget_drift(self, state: dict[str, Any]) -> list[DriftSignal]:
        """Check if budget spending is on track."""
        signals: list[DriftSignal] = []
        used = state.get("budget_used", 0.0)
        total = state.get("budget_total", 1.0)
        phase = state.get("phase", "")
        elapsed = state.get("elapsed_hours", 0.0)

        if total > 0:
            ratio = used / total
            # If >70% budget spent in first half of phases
            early_phases = {"vision_intake", "constitution", "taste_kernel", "static_fuzzing"}
            if phase in early_phases and ratio > 0.5:
                signals.append(DriftSignal(
                    category="budget",
                    severity="medium",
                    description=f"Budget spending too fast: {ratio:.0%} used in early phase '{phase}'",
                    evidence=f"Used {used}/{total} tokens",
                    correction="Reduce scope or increase budget allocation",
                ))

        return signals

    def _check_tempo_drift(self, state: dict[str, Any]) -> list[DriftSignal]:
        """Check if mission is progressing at expected tempo."""
        signals: list[DriftSignal] = []
        elapsed = state.get("elapsed_hours", 0.0)
        expected_max_hours = self.constitution.get("max_hours", 0)

        if expected_max_hours > 0 and elapsed > expected_max_hours:
            signals.append(DriftSignal(
                category="tempo",
                severity="high",
                description=f"Mission exceeded time budget: {elapsed:.1f}h > {expected_max_hours}h",
                evidence=f"Elapsed {elapsed:.1f} hours",
                correction="Prioritize remaining must-include items",
            ))

        return signals

    def _check_quality_drift(self, state: dict[str, Any], results: list[dict[str, Any]]) -> list[DriftSignal]:
        """Check if quality shortcuts are being taken."""
        signals: list[DriftSignal] = []
        must_include = self.completion_horizon.get("must_include", [])

        completed_items: set[str] = set()
        for r in results:
            for item in r.get("completed_items", []):
                completed_items.add(item)

        missing = [item for item in must_include if item not in completed_items]
        if missing and state.get("phase", "") in ("release", "user_simulation"):
            signals.append(DriftSignal(
                category="quality",
                severity="critical",
                description=f"Missing must-include items in late phase: {missing}",
                evidence=f"{len(missing)} items not yet completed",
                correction=f"Complete {missing} before proceeding to release",
            ))

        return signals

    def drift_trend(self) -> list[float]:
        """Return drift score history for trend analysis."""
        return [r.overall_score for r in self._history]

    def enforce(
        self,
        report: DriftReport,
        *,
        workspace: Path | None = None,
        checkpoint: str | None = None,
        on_alert: Any | None = None,
    ) -> DriftEnforcementResult:
        """Halt on drift and optionally roll back to a known checkpoint."""
        if not report.has_drift:
            return DriftEnforcementResult(False, False, checkpoint, "", report)

        alert = self._format_alert(report)
        if on_alert is not None:
            on_alert(alert, report)

        rolled_back = False
        if workspace is not None and checkpoint:
            rolled_back = self._rollback(workspace, checkpoint)

        return DriftEnforcementResult(
            halted=True,
            rolled_back=rolled_back,
            checkpoint=checkpoint,
            alert=alert,
            report=report,
        )

    def _format_alert(self, report: DriftReport) -> str:
        top = report.critical_signals or report.signals[:1]
        details = "; ".join(f"{s.category}:{s.severity}:{s.description}" for s in top)
        return f"Genesis drift score {report.overall_score:.2f} exceeded {self.DRIFT_THRESHOLD:.2f}: {details}"

    def _rollback(self, workspace: Path, checkpoint: str) -> bool:
        try:
            reset = subprocess.run(
                ["git", "reset", "--hard", checkpoint],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=60,
            )
            clean = subprocess.run(
                ["git", "clean", "-fd"],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return reset.returncode == 0 and clean.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False
