"""Checkpoint management — recovery points for crash resilience.

Creates named checkpoints during long-running tasks so that if the process
crashes or is interrupted, work can resume from the last checkpoint without
repeating completed work.

Checkpoint data includes:
  - Completed turn numbers
  - Accumulated cost and token usage
  - Active FIG state digest
  - Tool call history hashes
  - Pending permissions
  - Dirty file list
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.schemas.base import new_id


@dataclass
class Checkpoint:
    """A named recovery point within a run."""
    checkpoint_id: str = ""
    run_id: str = ""
    label: str = ""
    created_at: float = field(default_factory=time.time)
    turn_number: int = 0
    completed_turns: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    fig_digest: str = ""
    tool_calls_completed: int = 0
    tool_result_hashes: list[str] = field(default_factory=list)
    pending_permissions: list[str] = field(default_factory=list)
    dirty_files: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.checkpoint_id:
            self.checkpoint_id = new_id("ckpt")

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "run_id": self.run_id,
            "label": self.label,
            "created_at": self.created_at,
            "turn_number": self.turn_number,
            "completed_turns": self.completed_turns,
            "total_tokens": self.total_tokens,
            "total_cost_usd": self.total_cost_usd,
            "fig_digest": self.fig_digest,
            "tool_calls_completed": self.tool_calls_completed,
            "dirty_files": self.dirty_files,
            "metadata": self.metadata,
        }


class CheckpointManager:
    """Manages checkpoint creation, listing, and recovery.

    Checkpoints are stored as JSONL files in a checkpoints directory
    under the run output directory. Each checkpoint is a single JSON line.
    """

    def __init__(self, checkpoints_dir: Path, run_id: str = "") -> None:
        self._dir = checkpoints_dir
        self._run_id = run_id
        self._dir.mkdir(parents=True, exist_ok=True)

    def create(
        self,
        label: str,
        *,
        turn_number: int = 0,
        completed_turns: int = 0,
        total_tokens: int = 0,
        total_cost_usd: float = 0.0,
        fig_digest: str = "",
        tool_calls_completed: int = 0,
        tool_result_hashes: list[str] | None = None,
        pending_permissions: list[str] | None = None,
        dirty_files: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Checkpoint:
        """Create and persist a new checkpoint."""
        ckpt = Checkpoint(
            run_id=self._run_id,
            label=label,
            turn_number=turn_number,
            completed_turns=completed_turns,
            total_tokens=total_tokens,
            total_cost_usd=total_cost_usd,
            fig_digest=fig_digest,
            tool_calls_completed=tool_calls_completed,
            tool_result_hashes=tool_result_hashes or [],
            pending_permissions=pending_permissions or [],
            dirty_files=dirty_files or [],
            metadata=metadata or {},
        )
        self._write(ckpt)
        return ckpt

    def latest(self) -> Checkpoint | None:
        """Return the most recent checkpoint, or None if none exist."""
        checkpoints = self.list_all()
        return checkpoints[-1] if checkpoints else None

    def list_all(self) -> list[Checkpoint]:
        """Return all checkpoints in chronological order."""
        file_path = self._jsonl_path()
        if not file_path.exists():
            return []
        results: list[Checkpoint] = []
        for line in file_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                results.append(Checkpoint(**data))
            except (json.JSONDecodeError, TypeError):
                continue
        return results

    def find_by_label(self, label: str) -> Checkpoint | None:
        """Find a checkpoint by its label."""
        for ckpt in self.list_all():
            if ckpt.label == label:
                return ckpt
        return None

    def recovery_info(self) -> dict[str, Any]:
        """Return summary info for crash recovery."""
        ckpt = self.latest()
        if not ckpt:
            return {"has_checkpoint": False}
        return {
            "has_checkpoint": True,
            "checkpoint_id": ckpt.checkpoint_id,
            "label": ckpt.label,
            "turn_number": ckpt.turn_number,
            "completed_turns": ckpt.completed_turns,
            "total_tokens": ckpt.total_tokens,
            "total_cost_usd": ckpt.total_cost_usd,
            "dirty_files": len(ckpt.dirty_files),
            "age_seconds": time.time() - ckpt.created_at,
        }

    def _write(self, ckpt: Checkpoint) -> None:
        """Append a checkpoint to the JSONL file (atomic-ish)."""
        file_path = self._jsonl_path()
        line = json.dumps(ckpt.to_dict(), ensure_ascii=False) + "\n"
        file_path.write_text(
            file_path.read_text(encoding="utf-8") + line if file_path.exists() else line,
            encoding="utf-8",
        )

    def _jsonl_path(self) -> Path:
        return self._dir / f"checkpoints_{self._run_id or 'default'}.jsonl"


def compute_fig_digest(fig_data: str | dict) -> str:
    """Compute a stable digest of FIG state for checkpoint comparison."""
    if isinstance(fig_data, dict):
        fig_data = json.dumps(fig_data, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(fig_data.encode("utf-8")).hexdigest()[:16]
