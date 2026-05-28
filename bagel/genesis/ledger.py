"""Genesis Decision Ledger — append-only, persistent decision record with phase/slice context.

Extends the existing DecisionJournal with Genesis-specific fields:
- phase_id, slice_id for cross-phase tracking
- decision_class (A/B/C/D) from Decision Confidence Taxonomy
- blast_radius (local/slice/global) for impact assessment
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.schemas.base import StrictBaseModel


@dataclass
class GenesisDecisionEntry(StrictBaseModel):
    """Extended decision entry with Genesis-specific fields."""
    step_id: str = ""
    timestamp: str = ""
    decision: str = ""
    reason: str = ""
    confidence: float = 0.5
    alternatives: list[str] = field(default_factory=list)
    outcome: str | None = None
    evidence_basis: list[str] = field(default_factory=list)

    # Genesis-specific fields
    phase_id: str = ""
    slice_id: str | None = None
    decision_class: str = "B"       # A/B/C/D from Decision Confidence Taxonomy
    uncertainty_level: str = "medium"  # high | medium | low
    blast_radius: str = "local"    # local | slice | global
    reversible: bool = True
    artifact_path: str = ""        # file path of the decision artifact


class GenesisDecisionLedger:
    """Append-only decision ledger persisted as JSONL.

    Uses append-only JSONL for:
    1. No overwrite of historical decisions (audit trail)
    2. Simple implementation — no database needed
    3. Easy to parse and query with standard tools
    """

    def __init__(self, ledger_dir: Path) -> None:
        self.ledger_dir = ledger_dir
        self._file_path = ledger_dir / "decisions.jsonl"
        self._entries: list[GenesisDecisionEntry] = []

        if self._file_path.exists():
            self._load()

    def record(self, entry: GenesisDecisionEntry) -> None:
        """Record a new decision entry. Appends to JSONL."""
        # Validate
        if not entry.decision:
            raise ValueError("decision field is required")
        if not entry.timestamp:
            import datetime
            entry.timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

        self._entries.append(entry)
        self._flush()

    def update_outcome(self, step_id: str, outcome: str) -> None:
        """Update the outcome field for an existing entry."""
        for e in self._entries:
            if e.step_id == step_id:
                e.outcome = outcome
        # Re-flush all entries (append-only, so we rewrite)
        self._flush()

    def recent(self, n: int = 20) -> list[GenesisDecisionEntry]:
        """Return the N most recent entries."""
        return self._entries[-n:]

    def by_phase(self, phase_id: str) -> list[GenesisDecisionEntry]:
        """Return all entries for a specific phase."""
        return [e for e in self._entries if e.phase_id == phase_id]

    def by_slice(self, slice_id: str) -> list[GenesisDecisionEntry]:
        """Return all entries for a specific slice."""
        return [e for e in self._entries if e.slice_id == slice_id]

    def to_prompt_context(self, last_n: int = 20) -> str:
        """Render recent decisions as a prompt context string."""
        recent = self.recent(last_n)
        if not recent:
            return ""
        lines = ["## Recent Decisions"]
        for e in recent:
            phase_tag = f"[{e.phase_id}]" if e.phase_id else ""
            lines.append(f"- **{e.decision}** ({e.decision_class}, conf={e.confidence:.1f}) {phase_tag}")
            if e.reason:
                lines.append(f"  Reason: {e.reason[:100]}")
            if e.outcome:
                lines.append(f"  Outcome: {e.outcome}")
        return "\n".join(lines)

    def _flush(self) -> None:
        """Append current entry to JSONL (append-only semantics)."""
        self.ledger_dir.mkdir(parents=True, exist_ok=True)
        with open(self._file_path, "a", encoding="utf-8") as f:
            last_entry = self._entries[-1] if self._entries else None
            if last_entry:
                f.write(last_entry.model_dump_json() + "\n")

    def _load(self) -> None:
        """Load all entries from JSONL."""
        self._entries = []
        if not self._file_path.exists():
            return
        with open(self._file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    self._entries.append(GenesisDecisionEntry.model_validate_json(line))
                except Exception:
                    pass  # Skip malformed lines

    def summary(self) -> dict[str, Any]:
        """Return a summary of the ledger."""
        total = len(self._entries)
        by_class = {}
        by_phase = {}
        by_outcome = {"with_outcome": 0, "without_outcome": 0}

        for e in self._entries:
            by_class[e.decision_class] = by_class.get(e.decision_class, 0) + 1
            if e.phase_id:
                by_phase[e.phase_id] = by_phase.get(e.phase_id, 0) + 1
            if e.outcome:
                by_outcome["with_outcome"] += 1
            else:
                by_outcome["without_outcome"] += 1

        return {
            "total_entries": total,
            "by_decision_class": by_class,
            "by_phase": by_phase,
            "outcome_ratio": by_outcome,
        }