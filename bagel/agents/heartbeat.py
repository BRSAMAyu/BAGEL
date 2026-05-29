"""HeartbeatEmitter — non-blocking progress notifications for Autopilot mode.

Users running long tasks need passive awareness of agent status without
actively checking. HeartbeatEmitter pushes structured updates to multiple
channels: terminal bell, system notification, file log, webhook.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


class HeartbeatLevel(Enum):
    INFO = "info"
    MILESTONE = "milestone"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class HeartbeatEvent:
    level: HeartbeatLevel
    message: str
    iteration: int
    max_iterations: int
    cost_usd: float
    tokens: int
    belief_summary: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "level": self.level.value,
            "message": self.message,
            "iteration": self.iteration,
            "max_iterations": self.max_iterations,
            "cost_usd": self.cost_usd,
            "tokens": self.tokens,
            "belief_summary": self.belief_summary,
            "timestamp": self.timestamp,
            **self.extra,
        }


class HeartbeatEmitter:
    """Pushes structured progress notifications for Autopilot trust infrastructure.

    Channels:
    - file_log: append to .bagel/heartbeat.jsonl (can be tail -f monitored)
    - system_notification: macOS osascript notification
    - terminal_bell: ASCII BEL character
    """

    def __init__(self, project_root: Path, channels: list[str] | None = None) -> None:
        self._root = project_root
        self._bagel_dir = project_root / ".bagel"
        self._channels = channels or ["file_log"]
        self._last_emit_time = 0.0
        self._min_interval = 30.0  # minimum seconds between non-critical emits

    def emit(self, event: HeartbeatEvent) -> None:
        # Throttle non-critical events
        now = time.time()
        if event.level != HeartbeatLevel.CRITICAL:
            if now - self._last_emit_time < self._min_interval:
                return
        self._last_emit_time = now

        if "file_log" in self._channels:
            self._emit_file_log(event)
        if "system_notification" in self._channels:
            self._emit_system_notification(event)
        if "terminal_bell" in self._channels:
            self._emit_terminal_bell()

    def _emit_file_log(self, event: HeartbeatEvent) -> None:
        self._bagel_dir.mkdir(parents=True, exist_ok=True)
        log_path = self._bagel_dir / "heartbeat.jsonl"
        line = json.dumps(event.to_dict(), ensure_ascii=False)
        # Append-only JSONL: write complete line atomically.
        # Each line is a self-contained JSON object terminated by newline.
        # Use os.open with O_APPEND for atomic append on POSIX.
        try:
            fd = os.open(str(log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            try:
                os.write(fd, (line + "\n").encode("utf-8"))
            finally:
                os.close(fd)
        except OSError:
            # Fallback for any OS-level issues
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def _emit_system_notification(self, event: HeartbeatEvent) -> None:
        if os.name != "posix":
            return
        title = f"BAGEL-Coder: {event.level.value.upper()}"
        body = event.message
        if event.cost_usd > 0:
            body += f" (${event.cost_usd:.3f})"
        # Sanitize title and body to prevent AppleScript injection.
        # Strip characters that could break out of the string literal.
        import re
        body = re.sub(r'[^\w\s.,;:!?@#$%&*+\-/=()\[\]{}]', '', body)[:200]
        title = re.sub(r'[^\w\s.:!?@#$%&*+\-/=]', '', title)[:100]
        try:
            subprocess.run(
                [
                    "osascript", "-e",
                    f'display notification "{body}" with title "{title}"',
                ],
                capture_output=True,
                timeout=5,
            )
        except Exception:
            pass

    def _emit_terminal_bell(self) -> None:
        try:
            print("\a", end="", flush=True)
        except Exception:
            pass


@dataclass
class DiffStats:
    files_changed: int = 0
    lines_added: int = 0
    lines_removed: int = 0


@dataclass
class TestResults:
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    total: int = 0


@dataclass
class CostReport:
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    by_phase: dict[str, float] = field(default_factory=dict)


@dataclass
class DeliveryPackage:
    """Structured deliverable presented to user after Autopilot completes."""
    summary: str
    decision_journal_path: Path | None = None
    shadow_branch: str = ""
    diff_stats: DiffStats = field(default_factory=DiffStats)
    test_results: TestResults = field(default_factory=TestResults)
    cost_report: CostReport = field(default_factory=CostReport)
    confidence: float = 0.0
    review_hints: list[str] = field(default_factory=list)
    iterations_used: int = 0
    wall_clock_seconds: float = 0.0

    def present(self) -> str:
        lines = [
            "=" * 60,
            "BAGEL-Coder Autopilot Delivery Report",
            "=" * 60,
            "",
            f"Summary: {self.summary}",
            f"Confidence: {self.confidence:.0%}",
            f"Duration: {self.wall_clock_seconds / 60:.1f} min ({self.iterations_used} iterations)",
            "",
            "Changes:",
            f"  Files: {self.diff_stats.files_changed}",
            f"  +{self.diff_stats.lines_added} / -{self.diff_stats.lines_removed} lines",
            "",
            "Tests:",
            f"  Passed: {self.test_results.passed}/{self.test_results.total}",
            f"  Failed: {self.test_results.failed}",
            "",
            "Cost:",
            f"  Total: ${self.cost_report.total_cost_usd:.4f}",
            f"  Tokens: {self.cost_report.total_tokens:,}",
        ]
        if self.review_hints:
            lines.append("")
            lines.append("Review Focus Areas:")
            for hint in self.review_hints:
                lines.append(f"  - {hint}")
        lines.append("")
        lines.append("Actions: [a]ccept  [r]eject  [v]iew diff  [d]etailed report")
        return "\n".join(lines)
