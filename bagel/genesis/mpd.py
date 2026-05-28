"""Master Progress Document (MPD) — the survival mechanism for long-running missions.

When context is compacted, the MPD is the single source of truth that lets the agent
"remember" where it was, what was done, and what comes next. Persisted to
.bagel/progress.md as a human-readable + machine-parseable Markdown document.
"""
from __future__ import annotations

import time
import threading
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
        self._lock = threading.Lock()

    # ------------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------------

    def load(self, path: Path) -> bool:
        """Load MPD from a .bagel/progress.md file. Returns True if loaded."""
        with self._lock:
            self._file_path = path
            if not path.exists():
                return False
            content = path.read_text(encoding="utf-8")
            self._parse_markdown(content)
            return True

    def save(self, path: Path | None = None) -> None:
        """Persist MPD to .bagel/progress.md."""
        with self._lock:
            target = path or self._file_path
            if target is None:
                raise ValueError("No file path set. Call load() or pass path to save().")
            target.parent.mkdir(parents=True, exist_ok=True)
            temp_path = target.with_suffix(".tmp")
            temp_path.write_text(self._render_markdown(), encoding="utf-8")
            temp_path.replace(target)
            self._file_path = target
            self.updated_at = time.time()

    # ------------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------------

    def update_phase(self, phase_snapshot: PhaseSnapshot) -> None:
        """Update the current running phase."""
        with self._lock:
            self.current_phase = phase_snapshot
            self._sync_phase_lists(phase_snapshot)

    def complete_phase(self, phase_snapshot: PhaseSnapshot) -> None:
        """Mark a phase as completed/skipped/failed and update lists."""
        with self._lock:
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
        with self._lock:
            self.cost = CostSnapshot(
                total_usd=total_usd,
                by_role=by_role,
                total_tokens_in=tokens_in,
                total_tokens_out=tokens_out,
            )

    def update_current_slice(self, slice_snapshot: SliceSnapshot) -> None:
        with self._lock:
            self.current_slice = slice_snapshot

    def complete_slice(self, slice_snapshot: SliceSnapshot) -> None:
        with self._lock:
            if not any(s.id == slice_snapshot.id for s in self.completed_slices):
                self.completed_slices.append(slice_snapshot)
            if self.current_slice and self.current_slice.id == slice_snapshot.id:
                self.current_slice = None

    def add_blocking_issue(self, issue: str) -> None:
        with self._lock:
            if issue not in self.blocking_issues:
                self.blocking_issues.append(issue)

    def resolve_blocking_issue(self, issue: str) -> None:
        with self._lock:
            if issue in self.blocking_issues:
                self.blocking_issues.remove(issue)

    def set_next_steps(self, steps: list[str]) -> None:
        with self._lock:
            self.next_steps = steps

    def add_key_file(self, file_path: str) -> None:
        with self._lock:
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

        all_phase_ids = [p.id for p in self.completed_phases]
        if all_phase_ids:
            lines.append(f"## Completed Phases: {', '.join(all_phase_ids)}")
            for p in self.completed_phases:
                dur = f"{p.duration_seconds:.1f}s" if p.duration_seconds else "n/a"
                lines.append(f"- [{p.name}] commit={p.commit_sha[:8] if p.commit_sha else 'n/a'} duration={dur}")
            lines.append("")
        if self.skipped_phases:
            skip_ids = [p.id for p in self.skipped_phases]
            lines.append(f"## Skipped Phases: {', '.join(skip_ids)}")
            lines.append("")
        if self.failed_phases:
            fail_ids = [p.id for p in self.failed_phases]
            lines.append(f"## Failed Phases: {', '.join(fail_ids)}")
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
        import re
        lines = content.splitlines()
        i = 0
        in_completed_section = False
        in_blocking_section = False
        in_next_steps = False
        in_key_files = False

        while i < len(lines):
            line = lines[i].strip()
            in_completed_section = False
            in_blocking_section = False
            in_next_steps = False
            in_key_files = False

            if line.startswith("## Mission Type:"):
                self.mission_type = line.split(":", 1)[1].strip()

            elif line.startswith("## Product:"):
                self.product_name = line.split(":", 1)[1].strip()

            elif line.startswith("## Vision"):
                vision_lines = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    vision_lines.append(lines[i].strip())
                    i += 1
                self.vision = "\n".join(vision_lines).strip()
                continue

            elif line.startswith("## Current Phase:"):
                # Parse phase header: "## Current Phase: ◐ Phase Name (phase_id)"
                # Extract everything after "## Current Phase: "
                header_body = line.split(":", 2)[-1].strip()  # "◐ Phase Name (phase_id)"
                # Strip status icons
                for icon in ["○", "◐", "●", "⊘", "✕"]:
                    header_body = header_body.replace(icon, "").strip()
                # Extract (phase_id) from the last parenthesized group
                paren_idx = header_body.rfind("(")
                if paren_idx > 0:
                    phase_id = header_body[paren_idx + 1:].rstrip(")")
                    phase_name = header_body[:paren_idx].strip()
                else:
                    phase_id = header_body
                    phase_name = header_body

                status = "pending"
                started = 0.0
                commit = ""
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- Status:"):
                        status = sl.split(":", 1)[1].strip()
                    elif sl.startswith("- Commit:"):
                        commit = sl.split("`")[1] if "`" in sl else ""
                    i += 1
                if phase_id and status:
                    try:
                        ps = PhaseStatus(status)
                        self.current_phase = PhaseSnapshot(
                            id=phase_id,
                            name=phase_name,
                            status=ps,
                            commit_sha=commit,
                        )
                    except ValueError:
                        pass
                continue

            elif line.startswith("## Completed Phases:"):
                # Parse: "## Completed Phases: id1, id2, id3"
                phase_ids_str = line.split(":", 1)[1].strip()
                phase_ids = [pid.strip() for pid in phase_ids_str.split(",") if pid.strip()]
                # Parse following detail lines
                i += 1
                phase_details: dict[str, dict] = {}

                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    # Parse: "- [Phase Name] commit=abc123 duration=5.2s"
                    if sl.startswith("- ["):
                        match = re.match(r'-\s*\[([^\]]+)\]\s*commit=(\S+)\s*duration=(.+)', sl)
                        if match:
                            p_name = match.group(1)
                            p_commit = match.group(2)
                            p_dur_str = match.group(3)
                            dur = 0.0
                            try:
                                dur = float(p_dur_str.rstrip("s"))
                            except ValueError:
                                pass
                            # Match detail to phase_id by name similarity or position
                            matched_id = None
                            for pid in phase_ids:
                                if pid not in phase_details:
                                    # Check if name contains id or vice versa
                                    name_lower = p_name.lower().replace(" ", "_")
                                    pid_lower = pid.lower()
                                    if pid_lower in name_lower or name_lower in pid_lower:
                                        matched_id = pid
                                        break
                            if matched_id is None:
                                # Fallback: assign to first unmatched phase by position
                                for pid in phase_ids:
                                    if pid not in phase_details:
                                        matched_id = pid
                                        break
                            if matched_id:
                                phase_details[matched_id] = {"name": p_name, "commit": p_commit, "duration": dur}
                    i += 1

                # Reconstruct completed PhaseSnapshot objects
                for pid in phase_ids:
                    detail = phase_details.get(pid, {})
                    self.completed_phases.append(PhaseSnapshot(
                        id=pid,
                        name=detail.get("name", pid),
                        status=PhaseStatus.COMPLETED,
                        commit_sha=detail.get("commit", ""),
                        duration_seconds=detail.get("duration", 0.0),
                    ))
                continue

            elif line.startswith("## Skipped Phases:"):
                phase_ids_str = line.split(":", 1)[1].strip()
                skip_ids = [pid.strip() for pid in phase_ids_str.split(",") if pid.strip()]
                for sid in skip_ids:
                    self.skipped_phases.append(PhaseSnapshot(
                        id=sid,
                        name=sid,
                        status=PhaseStatus.SKIPPED,
                    ))
                i += 1
                continue

            elif line.startswith("## Failed Phases:"):
                phase_ids_str = line.split(":", 1)[1].strip()
                fail_ids = [pid.strip() for pid in phase_ids_str.split(",") if pid.strip()]
                for fid in fail_ids:
                    self.failed_phases.append(PhaseSnapshot(
                        id=fid,
                        name=fid,
                        status=PhaseStatus.FAILED,
                    ))
                i += 1
                continue

            elif line.startswith("## Blocking Issues"):
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- "):
                        issue_text = sl[2:].strip()
                        if issue_text.startswith("⚠️ "):
                            issue_text = issue_text[2:].strip()
                        self.blocking_issues.append(issue_text)
                    i += 1
                continue

            elif line.startswith("## Cost So Far:"):
                # Parse: "## Cost So Far: $2.5000"
                cost_str = line.split("$", 1)[-1].strip() if "$" in line else "0"
                try:
                    total = float(cost_str)
                except ValueError:
                    total = 0.0
                by_role: dict[str, float] = {}
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- ") and "$" in sl:
                        # Parse: "  - executor: $2.0000"
                        role_match = re.match(r'-\s*(\w+):\s*\$([0-9.]+)', sl)
                        if role_match:
                            by_role[role_match.group(1)] = float(role_match.group(2))
                    i += 1
                self.cost = CostSnapshot(total_usd=total, by_role=by_role)
                continue

            elif line.startswith("## Next Steps"):
                self.next_steps = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- "):
                        self.next_steps.append(sl[2:].strip())
                    i += 1
                continue

            elif line.startswith("## Key Files Modified"):
                self.key_files_modified = []
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("## "):
                    sl = lines[i].strip()
                    if sl.startswith("- `") and sl.endswith("`"):
                        self.key_files_modified.append(sl[3:-1])
                    i += 1
                continue

            elif line.startswith("## Last Updated:"):
                pass  # timestamp; we update below

            i += 1
        self.updated_at = time.time()