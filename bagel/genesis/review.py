"""Review Orchestrator — async independent review agents that don't block the main loop.

Key design: Review agents run in background threads, write results to
.bagel/reviews/{phase_id}_review.md, and signal critical issues back
to the main agent via shared state.
"""
from __future__ import annotations

import json
import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.config.loader import BagelConfig
from bagel.models.gateway import ChatMessage, ModelGateway


@dataclass
class ReviewReport:
    """Result of a review agent run."""
    phase_id: str
    success: bool
    findings: list[dict[str, Any]] = field(default_factory=list)  # {severity, type, description, location}
    critical_issues: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    report_path: Path | None = None
    error: str | None = None

    def has_critical(self) -> bool:
        return len(self.critical_issues) > 0

    def render_markdown(self) -> str:
        lines = [
            f"# Review Report — Phase: {self.phase_id}",
            "",
        ]
        if self.critical_issues:
            lines.append("## Critical Issues")
            for issue in self.critical_issues:
                lines.append(f"- 🔴 **{issue}**")
            lines.append("")
        if self.findings:
            lines.append("## Findings")
            for f in self.findings:
                sev_icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(f.get("severity", "low"), "⚪")
                lines.append(f"{sev_icon} **{f.get('type', 'issue')}** — {f.get('description', '')}")
                if f.get("location"):
                    lines.append(f"  Location: `{f.get('location')}`")
            lines.append("")
        if self.recommendations:
            lines.append("## Recommendations")
            for r in self.recommendations:
                lines.append(f"- {r}")
            lines.append("")
        if self.error:
            lines.append(f"## Error\n```\n{self.error}\n```")
        return "\n".join(lines)


class ReviewOrchestrator:
    """Manages async independent review agents.

    Reviews run in background threads without blocking the main REPL loop.
    Results are written to .bagel/reviews/ and surfaced via /review command.
    Critical issues are logged as blocking issues in MPD.
    """

    def __init__(
        self,
        reviews_dir: Path,
        config: BagelConfig | None = None,
        strongest_model: str = "claude-opus-4-7",
    ) -> None:
        self.reviews_dir = reviews_dir
        self.config = config or BagelConfig()
        self.strongest_model = strongest_model
        self._pending_reviews: dict[str, threading.Event] = {}
        self._completed_reviews: dict[str, ReviewReport] = {}
        self._blocking_issues: list[str] = []

    def dispatch_review(
        self,
        phase_id: str,
        phase_name: str,
        diff: str,
        mpd_snapshot: str,
        constitution_snippet: str = "",
        model_messages: list[ChatMessage] | None = None,
    ) -> str:
        """Dispatch a review agent. Returns immediately with a status message.

        The review runs in a background thread. Results are written to
        .bagel/reviews/{phase_id}_review.md when complete.
        """
        review_event = threading.Event()
        self._pending_reviews[phase_id] = review_event

        thread = threading.Thread(
            target=self._run_review,
            args=(phase_id, phase_name, diff, mpd_snapshot, constitution_snippet, model_messages),
            name=f"review-{phase_id}",
            daemon=True,
        )
        thread.start()

        return (
            f"[yellow]Review agent started for phase '{phase_id}' in background.[/yellow]\n"
            f"Results will be available at: .bagel/reviews/{phase_id}_review.md\n"
            f"Check with: /review {phase_id}"
        )

    def _run_review(
        self,
        phase_id: str,
        phase_name: str,
        diff: str,
        mpd_snapshot: str,
        constitution_snippet: str,
        model_messages: list[ChatMessage] | None,
    ) -> None:
        """Run the review agent in a background thread."""
        try:
            report = self._perform_review(phase_id, phase_name, diff, mpd_snapshot, constitution_snippet)

            # Write report to disk
            self.reviews_dir.mkdir(parents=True, exist_ok=True)
            report_path = self.reviews_dir / f"{phase_id}_review.md"
            report.report_path = report_path
            report_path.write_text(report.render_markdown(), encoding="utf-8")

            self._completed_reviews[phase_id] = report

            # Signal critical issues
            if report.has_critical():
                self._blocking_issues.extend(report.critical_issues)

        except Exception as exc:
            error_report = ReviewReport(
                phase_id=phase_id,
                success=False,
                error=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
            )
            self._completed_reviews[phase_id] = error_report
            report_path = self.reviews_dir / f"{phase_id}_review.md"
            report_path.write_text(error_report.render_markdown(), encoding="utf-8")
        finally:
            event = self._pending_reviews.pop(phase_id, None)
            if event is not None:
                event.set()

    def _perform_review(
        self,
        phase_id: str,
        phase_name: str,
        diff: str,
        mpd_snapshot: str,
        constitution_snippet: str,
    ) -> ReviewReport:
        """Perform the actual review using the strongest model."""
        findings: list[dict[str, Any]] = []
        critical_issues: list[str] = []
        recommendations: list[str] = []

        # For v1: do deterministic static analysis review
        # In production, this would call ModelGateway with strongest model

        # Check for obvious issues in diff
        diff_lines = diff.splitlines()
        for i, line in enumerate(diff_lines):
            # Check for TODO/FIXME left in production code
            if ("# TODO:" in line or "# FIXME:" in line) and "test" not in line.lower():
                findings.append({
                    "severity": "medium",
                    "type": "incomplete_implementation",
                    "description": f"TODO/FIXME comment found in code: {line.strip()[:80]}",
                    "location": f"line ~{i}",
                })
            # Check for hardcoded secrets
            if any(kw in line.lower() for kw in ["password", "secret", "api_key", "token"]) and "=" in line and not line.strip().startswith("#"):
                if any(hc in line.lower() for hc in ["fake", "test", "placeholder", "example", "dummy"]):
                    pass  # OK — test/placeholder value
                else:
                    critical_issues.append(f"Potential hardcoded credential near line {i}: {line.strip()[:60]}")

        # Phase-specific checks
        if phase_id == "skeleton":
            if "stub" not in diff.lower() and len(diff) > 5000:
                recommendations.append("Skeleton phase: ensure all stubs are registered in .bagel/stubs.json")
        elif phase_id == "value_slices":
            if not any("test" in f.lower() for f in diff.split()):
                recommendations.append("No test changes detected in this slice — ensure coverage")

        # Run model-based review if messages provided
        if diff:
            model_findings = self._model_review(diff, mpd_snapshot, constitution_snippet)
            if model_findings:
                findings.extend(model_findings)

        return ReviewReport(
            phase_id=phase_id,
            success=True,
            findings=findings,
            critical_issues=critical_issues,
            recommendations=recommendations,
        )

    def _model_review(
        self,
        diff: str,
        mpd_snapshot: str,
        constitution_snippet: str,
    ) -> list[dict[str, Any]]:
        """Run a lightweight model-based review (optional, v1 is deterministic)."""
        # v1: no model call — return deterministic findings only
        # In production: call ModelGateway with strongest model
        return []

    def get_review(self, phase_id: str) -> ReviewReport | None:
        """Get a completed review report."""
        return self._completed_reviews.get(phase_id)

    def get_blocking_issues(self) -> list[str]:
        """Get all critical issues from completed reviews."""
        return list(self._blocking_issues)

    def clear_blocking_issues(self) -> None:
        """Clear all blocking issues (after user addresses them)."""
        self._blocking_issues.clear()

    def list_reviews(self) -> list[str]:
        """List all completed review phase IDs."""
        return list(self._completed_reviews.keys())

    def is_review_pending(self, phase_id: str) -> bool:
        return phase_id in self._pending_reviews

    def wait_for_review(self, phase_id: str, timeout: float = 60.0) -> ReviewReport | None:
        """Wait for a specific review to complete. Returns None on timeout."""
        event = self._pending_reviews.get(phase_id)
        if event is None:
            return self._completed_reviews.get(phase_id)
        if event.wait(timeout=timeout):
            return self._completed_reviews.get(phase_id)
        return None