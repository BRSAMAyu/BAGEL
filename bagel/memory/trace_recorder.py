from __future__ import annotations

from typing import Any


class TraceRecorder:
    """Records the full path/trajectory of agent executions for post-hoc analysis."""

    def __init__(self) -> None:
        self.trajectory: list[dict[str, Any]] = []

    def record_event(self, event_type: str, actor: str, payload: dict[str, Any]) -> None:
        self.trajectory.append({
            "event_type": event_type,
            "actor": actor,
            "payload": payload,
        })

    def get_summary(self) -> dict[str, Any]:
        return {
            "total_steps": len(self.trajectory),
            "events": self.trajectory,
        }
