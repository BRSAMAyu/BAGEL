"""Phase State Machine — flexible phase management with skip and rollback support.

Unlike the rigid 17-state Genesis machine, this supports:
- Configurable phase skipping by project type
- Rollback to earlier phases (not arbitrary forward jumps)
- Phase dependency tracking
- Per-phase budgets and blocking conditions
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from bagel.genesis.mission import GENESIS_PHASES, SENTINEL_PHASES, Mission, Phase, PhaseStatus


@dataclass
class PhaseTransition:
    """Defines valid transitions between phases."""
    from_phase: str
    to_phase: str
    reason: str = ""


@dataclass
class PhaseStateMachine:
    """Flexible phase state machine supporting skip and rollback."""
    phases: list[Phase] = field(default_factory=list)
    _current_idx: int = 0
    _started_at: float = field(default_factory=time.time)

    # Which phases can be rolled back to from which current phase
    _rollback_allowed: dict[str, list[str]] = field(default_factory=lambda: {
        "value_slices": ["skeleton", "static_fuzzing"],
        "user_simulation": ["value_slices", "skeleton"],
        "release": ["skeleton", "static_fuzzing", "value_slices"],
    })

    # Which phases must be complete before a phase can start
    _dependencies: dict[str, list[str]] = field(default_factory=lambda: {
        "constitution": ["vision_intake"],
        "taste_kernel": ["constitution"],
        "static_fuzzing": ["constitution"],
        "skeleton": ["static_fuzzing"],
        "ghost_ship_gate": ["skeleton"],
        "value_slices": ["ghost_ship_gate"],
        "user_simulation": ["value_slices"],
        "release": ["value_slices", "user_simulation"],
    })

    @classmethod
    def from_mission(cls, mission: Mission) -> PhaseStateMachine:
        phases = mission.get_phases()
        return cls(phases=phases, _current_idx=0)

    @classmethod
    def from_phases(cls, phases: list[Phase]) -> PhaseStateMachine:
        return cls(phases=phases, _current_idx=0)

    def current_phase(self) -> Phase | None:
        if 0 <= self._current_idx < len(self.phases):
            return self.phases[self._current_idx]
        return None

    def current_index(self) -> int:
        return self._current_idx

    def is_complete(self) -> bool:
        return self._current_idx >= len(self.phases)

    def advance(self) -> Phase | None:
        """Move to next phase. Returns the new current phase or None if done."""
        self._current_idx += 1
        return self.current_phase()

    def can_go_back(self, to_phase_id: str) -> bool:
        """Check if rollback to a previous phase is allowed."""
        current = self.current_phase()
        if current is None:
            return False
        return to_phase_id in self._rollback_allowed.get(current.id, [])

    def can_start_phase(self, phase_id: str) -> tuple[bool, str]:
        """Check if a phase can be started based on dependencies.

        Returns (can_start, reason_if_not).
        """
        deps = self._dependencies.get(phase_id, [])
        for dep_id in deps:
            dep_phase = next((p for p in self.phases if p.id == dep_id), None)
            if dep_phase is None:
                continue  # unknown dependency, allow
            if dep_phase.status != PhaseStatus.COMPLETED and dep_phase.status != PhaseStatus.SKIPPED:
                return False, f"Dependency {dep_id} not completed (status: {dep_phase.status.value})"
        return True, ""

    def goto(self, phase_id: str) -> tuple[bool, str]:
        """Jump to a specific phase. Only allows forward jumps or permitted rollbacks.

        Returns (success, error_message).
        """
        for i, p in enumerate(self.phases):
            if p.id == phase_id:
                if i > self._current_idx:
                    # Forward jump: check dependencies
                    can_start, reason = self.can_start_phase(phase_id)
                    if not can_start:
                        return False, reason
                elif i < self._current_idx:
                    # Rollback: check if allowed
                    if not self.can_go_back(phase_id):
                        return False, f"Rollback from {self.current_phase().id} to {phase_id} not allowed"
                self._current_idx = i
                return True, ""
        return False, f"Phase {phase_id} not found"

    def mark_running(self) -> Phase | None:
        p = self.current_phase()
        if p:
            p.status = PhaseStatus.RUNNING
            p.started_at = time.time()
        return p

    def mark_completed(self) -> Phase | None:
        p = self.current_phase()
        if p:
            p.status = PhaseStatus.COMPLETED
            p.completed_at = time.time()
            p.duration = p.completed_at - p.started_at if p.started_at else 0.0
        return p

    def mark_skipped(self) -> Phase | None:
        p = self.current_phase()
        if p:
            p.status = PhaseStatus.SKIPPED
            p.completed_at = time.time()
        return p

    def mark_failed(self, error: str = "") -> Phase | None:
        p = self.current_phase()
        if p:
            p.status = PhaseStatus.FAILED
            p.completed_at = time.time()
            p.metadata["error"] = error
        return p

    def get_completed_phases(self) -> list[Phase]:
        return [p for p in self.phases if p.status == PhaseStatus.COMPLETED]

    def get_failed_phases(self) -> list[Phase]:
        return [p for p in self.phases if p.status == PhaseStatus.FAILED]

    def get_summary(self) -> dict[str, Any]:
        """Return a summary dict for MPD reporting."""
        completed = self.get_completed_phases()
        failed = self.get_failed_phases()
        skipped = [p for p in self.phases if p.status == PhaseStatus.SKIPPED]
        return {
            "total_phases": len(self.phases),
            "completed": [p.id for p in completed],
            "failed": [p.id for p in failed],
            "skipped": [p.id for p in skipped],
            "current": self.current_phase().id if self.current_phase() else None,
            "is_complete": self.is_complete(),
            "total_duration": sum(p.duration_seconds() for p in completed),
        }