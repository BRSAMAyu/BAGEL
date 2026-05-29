"""Audit Log — structured logging for all agent actions.

Records every tool call, model request, file edit, and decision
for post-hoc analysis, debugging, and compliance.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AuditEntry:
    timestamp: float = field(default_factory=time.time)
    action: str = ""
    actor: str = "agent"
    target: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    risk_level: str = "low"
    approved: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "action": self.action,
            "actor": self.actor,
            "target": self.target,
            "details": self.details,
            "risk_level": self.risk_level,
            "approved": self.approved,
        }


class AuditLog:
    """Structured audit log for all agent actions.

    Auto-flushes to disk when in-memory entries exceed _max_in_memory,
    preventing unbounded memory growth during long runs.
    """

    _max_in_memory = 10_000

    def __init__(self, log_dir: Path | None = None) -> None:
        self._entries: list[AuditEntry] = []
        self._log_dir = log_dir
        self._flushed_count = 0
        if log_dir:
            log_dir.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        action: str,
        target: str = "",
        details: dict[str, Any] | None = None,
        actor: str = "agent",
        risk_level: str = "low",
        approved: bool = True,
    ) -> AuditEntry:
        entry = AuditEntry(
            action=action,
            actor=actor,
            target=target,
            details=details or {},
            risk_level=risk_level,
            approved=approved,
        )
        self._entries.append(entry)
        # Auto-flush when in-memory entries exceed limit
        if len(self._entries) >= self._max_in_memory and self._log_dir:
            self._auto_flush()
        return entry

    def _auto_flush(self) -> None:
        """Flush oldest entries to disk and trim from memory."""
        if not self._log_dir:
            return
        path = self._log_dir / "audit_autoflush.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            for entry in self._entries[:self._max_in_memory // 2]:
                f.write(json.dumps(entry.to_dict()) + "\n")
        self._flushed_count += len(self._entries[:self._max_in_memory // 2])
        self._entries = self._entries[self._max_in_memory // 2:]

    def query(
        self,
        action: str | None = None,
        actor: str | None = None,
        risk_level: str | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[AuditEntry]:
        results = self._entries
        if action:
            results = [e for e in results if e.action == action]
        if actor:
            results = [e for e in results if e.actor == actor]
        if risk_level:
            results = [e for e in results if e.risk_level == risk_level]
        if since:
            results = [e for e in results if e.timestamp >= since]
        return results[-limit:]

    def save(self, run_id: str) -> Path | None:
        if not self._log_dir:
            return None
        path = self._log_dir / f"audit_{run_id}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for entry in self._entries:
                f.write(json.dumps(entry.to_dict()) + "\n")
        return path

    @classmethod
    def load(cls, path: Path) -> AuditLog:
        log = cls(log_dir=path.parent)
        if not path.exists():
            return log
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    log._entries.append(AuditEntry(
                        timestamp=data.get("timestamp", 0),
                        action=data.get("action", ""),
                        actor=data.get("actor", "agent"),
                        target=data.get("target", ""),
                        details=data.get("details", {}),
                        risk_level=data.get("risk_level", "low"),
                        approved=data.get("approved", True),
                    ))
                except (json.JSONDecodeError, KeyError):
                    continue
        return log

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    def high_risk_count(self) -> int:
        return sum(1 for e in self._entries if e.risk_level in ("high", "dangerous"))
