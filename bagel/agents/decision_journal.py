"""Decision Journal — structured log of agent decisions for long-running task recovery.

When an autopilot task runs for hours and is interrupted, the Decision Journal
provides the "inherited memory" that a new LLM session needs to continue
intelligently instead of starting from scratch.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class DecisionEntry:
    step_id: str
    timestamp: str
    decision: str
    reason: str
    confidence: float
    alternatives: list[str] = field(default_factory=list)
    outcome: str | None = None
    evidence_basis: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "step_id": self.step_id,
            "timestamp": self.timestamp,
            "decision": self.decision,
            "reason": self.reason,
            "confidence": self.confidence,
            "alternatives": self.alternatives,
            "outcome": self.outcome,
            "evidence_basis": self.evidence_basis,
        }

    @classmethod
    def from_dict(cls, d: dict) -> DecisionEntry:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


class DecisionJournal:
    """Persistent structured log of agent decisions.

    Used by:
    - Autopilot mode: records every significant decision for recovery
    - Dashboard: displays decision timeline to user
    - Delivery report: summarizes key decisions
    """

    def __init__(self) -> None:
        self._entries: list[DecisionEntry] = []
        self._step_counter = 0

    def record(
        self,
        decision: str,
        reason: str,
        confidence: float,
        alternatives: list[str] | None = None,
        evidence_basis: list[str] | None = None,
    ) -> DecisionEntry:
        self._step_counter += 1
        entry = DecisionEntry(
            step_id=f"step_{self._step_counter:04d}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            decision=decision,
            reason=reason,
            confidence=max(0.0, min(1.0, confidence)),
            alternatives=alternatives or [],
            evidence_basis=evidence_basis or [],
        )
        self._entries.append(entry)
        return entry

    def update_outcome(self, step_id: str, outcome: str) -> None:
        for entry in self._entries:
            if entry.step_id == step_id:
                entry.outcome = outcome
                return

    def recent(self, n: int = 20) -> list[DecisionEntry]:
        return self._entries[-n:]

    def to_prompt_context(self, last_n: int = 20) -> str:
        if not self._entries:
            return ""
        entries = self._entries[-last_n:]
        lines = ["## Previous Agent Decisions (inherited memory)\n"]
        for e in entries:
            outcome_str = f" → {e.outcome}" if e.outcome else ""
            lines.append(
                f"- [{e.step_id}] {e.decision}{outcome_str}\n"
                f"  Reason: {e.reason}\n"
                f"  Confidence: {e.confidence:.2f}"
            )
        return "\n".join(lines)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = [e.to_dict() for e in self._entries]
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> DecisionJournal:
        journal = cls()
        if not path.exists():
            return journal
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return journal
        if not isinstance(data, list):
            return journal
        for d in data:
            if not isinstance(d, dict):
                continue
            try:
                entry = DecisionEntry.from_dict(d)
                journal._entries.append(entry)
                if entry.step_id.startswith("step_"):
                    try:
                        num = int(entry.step_id.split("_")[1])
                        journal._step_counter = max(journal._step_counter, num)
                    except (IndexError, ValueError):
                        pass
            except (TypeError, KeyError):
                continue
        return journal

    @property
    def entry_count(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> list[DecisionEntry]:
        return list(self._entries)
