"""Master Progress Document (MPD) — the survival mechanism for long-running missions.

When context is compacted, the MPD is the single source of truth that lets the agent
"remember" where it was, what was done, and what comes next. Persisted to
.bagel/progress.md as a human-readable + machine-parseable Markdown document.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bagel.schemas.base import StrictBaseModel
from bagel.genesis.mission import PhaseStatus


@dataclass
class PhaseSnapshot:
    """Frozen snapshot of a phase at the time it was completed/skipped."""
    id: str
    name: str
    status: PhaseStatus
    started_at: float = 0.0
    completed_at: float = 0.0
    commit_sha: str = ""
    duration_seconds: float = 0.0
    summary: str = ""   # one-line mpd_entry


class CostSnapshot(StrictBaseModel):
    total_usd: float = 0.0
    by_role: dict[str, float] = {}
    total_tokens_in: int = 0
    total_tokens_out: int = 0


@dataclass
class SliceSnapshot:
    """Snapshot of a Value Slice at completion."""
    id: str
    name: str
    status: str  # "completed", "failed", "pending"
    completed_at: float = 0.0
    summary: str = ""


class MasterProgressDocument:
    """Manages .bagel/progress.md — the living document of mission progress.

    The Markdown file serves two purposes:
    1. Human-readable status dashboard
    2. Machine-parseable for context injection after compaction
    """

    PROGRESS_FILENAME = "progress.md"

    def __init__(
        self,
        mission_type: str = "genesis",
        vision: str = "",
        product_name: str = "",
    ) -> None:
        self.mission_type = mission_type
        self.vision = vision
        self.product_name = product_name
        self.current_phase: PhaseSnapshot | None = None
        self.completed_phases: list[PhaseSnapshot] = []
        self.skipped_phases: list[PhaseSnapshot] = []
        self.failed_phases: list[PhaseSnapshot] = []
        self.current_slice: SliceSnapshot | None = None
        self.completed_slices: list[SliceSnapshot] = []
        self.blocking_issues: list[str] = []
        self.key_files_modified: list[str] = []
        self.next_steps: list[str] = []
        self.cost: CostSnapshot = CostSnapshot()
        self.created_at: float = time.time()
        self.updated_at: float = time.time()
        self._file_path: Path | None = None

    # ------------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------------

    def load(self, path: Path) -> bool:
        """Load MPD from a .bagel/progress.md file. Returns True if loaded."""
        self._file_path = path
        if not path.exists():
            return False
        content = path.read_text(encoding="utf-8")
        self._parse_markdown(content)
        return True

    def save(self, path: Path | None = None) -> None:
        """Persist MPD to .bagel/progress.md."""
        target = path or self._file_path
        if target is None:
            raise ValueError("No file path set. Call load() or pass path to save().")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self._render_markdown(), encoding="utf-8")
        self._file_path = target
        self.updated_at = time.time()

    # ------------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------------

    def update_phase(self, phase_snapshot: PhaseSnapshot) -> None:
        """Update the current running phase."""
        self.current_phase = phase_snapshot
        self._sync_phase_lists(phase_snapshot)

    def complete_phase(self, phase_snapshot: PhaseSnapshot) -> None:
        """Mark a phase as completed/skipped/failed and update lists."""
        self._sync_phase_lists(phase_snapshot)
        if phase_snapshot.status == PhaseStatus.COMPLETED:
            if not any(p.id == phase_snapshot.id for p in self.completed_phases):
                self.completed_phases.append(phase_snapshot)
        elif phase_snapshot.status == PhaseStatus.SKIPPED:
            if not any(p.id == phase_snapshot.id for p in self.skipped_phases):
                self.skipped_phases.append(phase_snapshot)
        elif phase_snapshot.status == PhaseStatus.FAILED:
            if not any(p.id == phase_snapshot.id for p in self.failed_phases):
                self.failed_phases.append(phase_snapshot)
        if self.current_phase and self.current_phase.id == phase_snapshot.id:
            self.current_phase = None

    def _sync_phase_lists(self, phase: PhaseSnapshot) -> None:
        """Keep completed/skipped/failed lists in sync with a phase update."""
        for lst, attr in [
            (self.completed_phases, "completed_phases"),
            (self.skipped_phases, "skipped_phases"),
            (self.failed_phases, "failed_phases"),
        ]:
            for i, existing in enumerate(lst):
                if existing.id == phase.id:
                    lst[i] = phase
                    return

    def update_cost(self, total_usd: float, by_role: dict[str, float], tokens_in: int = 0, tokens_out: int = 0) -> None:
        self.cost = CostSnapshot(
            total_usd=total_usd,
            by_role=by_role,
            total_tokens_in=tokens_in,
            total_tokens_out=tokens_out,
        )

    def update_current_slice(self, slice_snapshot: SliceSnapshot) -> None:
        self.current_slice = slice_snapshot

    def complete_slice(self, slice_snapshot: SliceSnapshot) -> None:
        if not any(s.id == slice_snapshot.id for s in self.completed_slices):
            self.completed_slices.append(slice_snapshot)
        if self.current_slice and self.current_slice.id == slice_snapshot.id:
            self.current_slice = None

    def add_blocking_issue(self, issue: str) -> None:
        if issue not in self.blocking_issues:
            self.blocking_issues.append(issue)

    def resolve_blocking_issue(self, issue: str) -> None:
        if issue in self.blocking_issues:
            self.blocking_issues.remove(issue)

    def set_next_steps(self, steps: list[str]) -> None:
        self.next_steps = steps

    def add_key_file(self, file_path: str) -> None:
        if file_path not in self.key_files_modified:
            self.key_files_modified.append(file_path)
        # Keep last 50 files max
        if len(self.key_files_modified) > 50:
            self.key_files_modified = self.key_files_modified[-50:]

    # ------------------------------------------------------------------------
    # System Prompt injection
    # ------------------------------------------------------------------------

    def to_system_prompt(self) -> str:
        """Render MPD as a compact system prompt for injection after context compaction.

        This is the core "survival mechanism" — when context is compacted, this text
        gets prepended to the new context so the agent knows where it left off.
        """
        lines = [
            "# BAGEL Genesis — Mission Progress (Context Recovery)",
            f"**Mission Type:** {self.mission_type}",
            f"**Product:** {self.product_name or '(unnamed)'}",
            "",
        ]

        if self.current_phase:
            lines.append(f"**Current Phase:** {self.current_phase.name} ({self.current_phase.id})")
            lines.append(f"**Phase Status:** {self.current_phase.status.value}")
        else:
            lines.append("**Current Phase:** (idle)")

        completed_ids = [p.id for p in self.completed_phases]
        skipped_ids = [p.id for p in self.skipped_phases]
        failed_ids = [p.id for p in self.failed_phases]

        lines.append(f"**Completed Phases:** {', '.join(completed_ids) or 'none'}")
        lines.append(f"**Skipped Phases:** {', '.join(skipped_ids) or 'none'}")
        if failed_ids:
            lines.append(f"**Failed Phases:** {', '.join(failed_ids)}")

        if self.current_slice:
            lines.append(f"**Current Slice:** {self.current_slice.id} — {self.current_slice.name}")
        completed_slice_ids = [s.id for s in self.completed_slices]
        if completed_slice_ids:
            lines.append(f"**Completed Slices:** {', '.join(completed_slice_ids)}")

        if self.blocking_issues:
            lines.append("")
            lines.append("**⚠️ Blocking Issues:**")
            for issue in self.blocking_issues:
                lines.append(f"  - {issue}")

        if self.next_steps:
            lines.append("")
            lines.append("**Next Steps:**")
            for step in self.next_steps[:5]:
                lines.append(f"  - {step}")

        lines.extend([
            "",
            f"**Cost So Far:** ${self.cost.total_usd:.4f}",
            f"**Key Files:** {', '.join(self.key_files_modified[-10:])}",
            f"**Last Updated:** {datetime.fromtimestamp(self.updated_at, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        ])

        return "\n".join(lines)

    # ------------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------------

    def _render_markdown(self) -> str:
        lines = [
            "# BAGEL Genesis Progress",
            "",
            f"## Vision",
            f"{self.vision or '(not set)'}",
            "",
            f"## Mission Type: {self.mission_type}",
            f"## Product: {self.product_name or '(unnamed)'}",
            "",
        ]

        if self.current_phase:
            phase = self.current_phase
            status_icon = {"pending": "○", "running": "◐", "completed": "●",
                           "skipped": "⊘", "failed": "✕"}.get(phase.status.value, "?")
            lines.extend([
                f"## Current Phase: {status_icon} {phase.name} ({phase.id})",
                f"- Status: {phase.status.value}",
                f"- Started: {datetime.fromtimestamp(phase.started_at, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if phase.started_at else 'not started'}",
            ])
            if phase.commit_sha:
                lines.append(f"- Commit: `{phase.commit_sha[:8]}`")
            lines.append("")

        all_phase_ids = [p.id for p in (self.completed_phases + self.skipped_phases + self.failed_phases)]
        if all_phase_ids:
            lines.append(f"## Completed Phases: {', '.join(all_phase_ids)}")
            for p in self.completed_phases:
                dur = f"{p.duration_seconds:.1f}s" if p.duration_seconds else "n/a"
                lines.append(f"- [{p.name}] commit={p.commit_sha[:8] if p.commit_sha else 'n/a'} duration={dur}")
            if self.skipped_phases:
                lines.append("**Skipped:** " + ", ".join(p.name for p in self.skipped_phases))
            if self.failed_phases:
                lines.append("**Failed:** " + ", ".join(p.name for p in self.failed_phases))
            lines.append("")

        if self.current_slice or self.completed_slices:
            lines.append("## Value Slices")
            if self.current_slice:
                lines.append(f"- **Current:** {self.current_slice.id} — {self.current_slice.name}")
            for s in self.completed_slices:
                lines.append(f"- [x] {s.id} — {s.name}")
            lines.append("")

        if self.blocking_issues:
            lines.append("## Blocking Issues")
            for issue in self.blocking_issues:
                lines.append(f"- ⚠️ {issue}")
            lines.append("")

        lines.extend([
            f"## Cost So Far: ${self.cost.total_usd:.4f}",
        ])
        if self.cost.by_role:
            role_lines = [f"  - {role}: ${cost:.4f}" for role, cost in self.cost.by_role.items()]
            lines.extend(role_lines)
        lines.append("")

        if self.next_steps:
            lines.append("## Next Steps")
            for step in self.next_steps:
                lines.append(f"- {step}")
            lines.append("")

        if self.key_files_modified:
            lines.append(f"## Key Files Modified (last {min(10, len(self.key_files_modified))})")
            for f in self.key_files_modified[-10:]:
                lines.append(f"- `{f}`")
            lines.append("")

        lines.append(f"## Last Updated: {datetime.fromtimestamp(self.updated_at, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
        return "\n".join(lines)

    # ------------------------------------------------------------------------
    # Parsing (for load)
    # ------------------------------------------------------------------------

    def _parse_markdown(self, content: str) -> None:
        """Parse a .bagel/progress.md back into this MPD object."""
        lines = content.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line.startswith("## Mission Type:"):
                self.mission_type = line.split(":", 1)[1].strip()
            elif line.startswith("## Product:"):
                self.product_name = line.split(":", 1)[1].strip()
            elif line.startswith("## Vision"):
                # Collect vision text (until next ##)
                vision_lines = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    vision_lines.append(lines[i].strip())
                    i += 1
                self.vision = "\n".join(vision_lines).strip()
                continue
            elif line.startswith("## Current Phase:"):
                # Parse current phase
                status = "pending"
                started = 0.0
                commit = ""
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- Status:"):
                        status = sl.split(":", 1)[1].strip()
                    i += 1
                continue
            i += 1
        self.updated_at = time.time()