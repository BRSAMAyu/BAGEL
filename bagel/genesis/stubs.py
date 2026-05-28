"""Stub Registry — tracks all stubs from skeleton phase through replacement.

Every stub is registered with:
- Strong-type contract schema
- Allowed behaviors (success, timeout, failure cases)
- Expiration date
- Dependent components
- Replacement tests
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from bagel.schemas.base import StrictBaseModel, new_id


@dataclass
class StubRecord(StrictBaseModel):
    """A registered stub in the system."""
    id: str = field(default_factory=lambda: new_id("stub"))
    name: str = ""
    type: Literal["ai_pipeline_stub", "api_stub", "data_stub", "ui_stub"] = "api_stub"
    contract_schema: str = ""          # Path to the JSON schema file
    status: Literal["stub", "implemented", "deprecated"] = "stub"
    allowed_behaviors: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)  # slice IDs or component names that depend on this stub
    replacement_tests: list[str] = field(default_factory=list)
    expires_at: str | None = None      # ISO date string, e.g. "2026-06-01"
    created_at: str = ""
    implemented_at: str | None = None
    notes: str = ""

    def is_expired(self) -> bool:
        """Check if the stub has expired past its deadline."""
        if not self.expires_at:
            return False
        import datetime
        try:
            expiry = datetime.date.fromisoformat(self.expires_at)
            return datetime.date.today() > expiry
        except ValueError:
            return False

    def is_blocking(self) -> bool:
        """Stub is blocking if it's expired or deprecated but not implemented."""
        return (self.is_expired() or self.status == "deprecated") and self.status != "implemented"


class StubRegistry:
    """Registry of all stubs in the project.

    Persisted to .bagel/stubs.json. Each stub is tracked from creation
    (skeleton phase) through replacement (value slice phase).
    """

    def __init__(self, stubs_file: Path | None = None) -> None:
        self.stubs_file = stubs_file
        self.records: list[StubRecord] = []
        if stubs_file and stubs_file.exists():
            self._load()

    def register(self, stub: StubRecord) -> None:
        """Register a new stub."""
        if not stub.created_at:
            import datetime
            stub.created_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        # Check for duplicate ID
        if any(s.id == stub.id for s in self.records):
            return  # Already registered
        self.records.append(stub)
        self._save()

    def mark_implemented(self, stub_id: str) -> None:
        """Mark a stub as implemented."""
        import datetime
        for s in self.records:
            if s.id == stub_id:
                s.status = "implemented"
                s.implemented_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._save()

    def mark_deprecated(self, stub_id: str, reason: str = "") -> None:
        """Mark a stub as deprecated."""
        for s in self.records:
            if s.id == stub_id:
                s.status = "deprecated"
                s.notes = (s.notes + f"\n[deprecated] {reason}").strip()
        self._save()

    def list_stubs(self, status: str | None = None) -> list[StubRecord]:
        """List stubs, optionally filtered by status."""
        if status:
            return [s for s in self.records if s.status == status]
        return self.records

    def blocking_stubs(self) -> list[StubRecord]:
        """Return stubs that are expired/deprecated but not implemented."""
        return [s for s in self.records if s.is_blocking()]

    def get_by_id(self, stub_id: str) -> StubRecord | None:
        for s in self.records:
            if s.id == stub_id:
                return s
        return None

    def _save(self) -> None:
        if self.stubs_file:
            self.stubs_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "stubs": [s.model_dump(mode="json") for s in self.records],
                "version": "1.0",
            }
            self.stubs_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _load(self) -> None:
        if not self.stubs_file or not self.stubs_file.exists():
            return
        try:
            data = json.loads(self.stubs_file.read_text(encoding="utf-8"))
            self.records = [StubRecord.model_validate(s) for s in data.get("stubs", [])]
        except (json.JSONDecodeError, Exception):
            self.records = []

    def render_closeout_report(self) -> str:
        """Render a stub closeout report for the delivery package."""
        total = len(self.records)
        implemented = len([s for s in self.records if s.status == "implemented"])
        still_stub = len([s for s in self.records if s.status == "stub"])
        blocking = len(self.blocking_stubs())

        lines = [
            "# Stub Closeout Report",
            "",
            f"**Total stubs registered:** {total}",
            f"**Implemented:** {implemented} ({100*implemented/max(total,1):.0f}%)",
            f"**Still stubbed:** {still_stub}",
            f"**Blocking (expired/not implemented):** {blocking}",
            "",
        ]

        if blocking > 0:
            lines.append("## Blocking Stubs")
            for s in self.blocking_stubs():
                lines.append(f"- 🔴 **{s.name}** ({s.id}) — expires {s.expires_at or 'N/A'}")
                if s.dependents:
                    lines.append(f"  Dependents: {', '.join(s.dependents)}")
            lines.append("")

        if still_stub > 0:
            lines.append("## Remaining Stubs")
            for s in self.records:
                if s.status == "stub":
                    lines.append(f"- ⚠️ **{s.name}** ({s.id})")
                    if s.expires_at:
                        lines.append(f"  Expires: {s.expires_at}")
            lines.append("")

        return "\n".join(lines)