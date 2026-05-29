"""Agent Checkpoint — persist agent state for recovery.

Saves agent state to disk so interrupted runs can resume without
losing progress. Uses git stash + decision journal for full recovery.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class CheckpointState:
    task_id: str
    iteration: int
    status: str
    completed_steps: list[str] = field(default_factory=list)
    pending_steps: list[str] = field(default_factory=list)
    decision_summary: list[dict[str, Any]] = field(default_factory=list)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "iteration": self.iteration,
            "status": self.status,
            "completed_steps": self.completed_steps,
            "pending_steps": self.pending_steps,
            "decision_summary": self.decision_summary,
            "timestamp": self.timestamp,
        }


class CheckpointManager:
    """Manages agent state checkpoints for recovery."""

    def __init__(self, runs_dir: Path) -> None:
        self._runs_dir = runs_dir
        self._runs_dir.mkdir(parents=True, exist_ok=True)

    def save(self, state: CheckpointState) -> Path:
        task_dir = self._runs_dir / state.task_id
        task_dir.mkdir(exist_ok=True)
        path = task_dir / f"checkpoint_{state.iteration:04d}.json"
        path.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")
        return path

    def load_latest(self, task_id: str) -> CheckpointState | None:
        task_dir = self._runs_dir / task_id
        if not task_dir.exists():
            return None
        checkpoints = sorted(task_dir.glob("checkpoint_*.json"))
        if not checkpoints:
            return None
        data = json.loads(checkpoints[-1].read_text(encoding="utf-8"))
        return CheckpointState(
            task_id=data["task_id"],
            iteration=data["iteration"],
            status=data["status"],
            completed_steps=data.get("completed_steps", []),
            pending_steps=data.get("pending_steps", []),
            decision_summary=data.get("decision_summary", []),
            timestamp=data.get("timestamp", 0.0),
        )

    def list_checkpoints(self, task_id: str) -> list[Path]:
        task_dir = self._runs_dir / task_id
        if not task_dir.exists():
            return []
        return sorted(task_dir.glob("checkpoint_*.json"))
