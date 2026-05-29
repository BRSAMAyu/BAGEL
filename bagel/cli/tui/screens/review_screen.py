"""Review Screen — display audit/review results."""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS


class ReviewScreen(Screen):
    """Display review agent findings and audit reports."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, review_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.review_data = review_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]Review & Audit[/bold]", id="plan_title"),
            VerticalScroll(
                *self._review_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _review_widgets(self) -> list[Static]:
        if not self.review_data:
            return [Static("[dim]No review data available[/dim]")]

        widgets: list[Static] = []

        # Overall verdict
        verdict = self.review_data.get("verdict", "unknown")
        color = "#4caf50" if verdict == "PASS" else "#f44336"
        widgets.append(Static(f"\n[bold {color}]Verdict: {verdict}[/bold {color}]"))

        # Issues
        issues = self.review_data.get("issues", [])
        if issues:
            widgets.append(Static(f"\n[bold]Issues ({len(issues)})[/bold]"))
            for issue in issues:
                severity = issue.get("severity", "info")
                sev_color = {"critical": "#f44336", "high": "#ff5722", "medium": "#ff9800", "info": "#757575"}.get(severity, "#757575")
                desc = issue.get("description", str(issue))[:80]
                widgets.append(Static(f"  [{sev_color}][{severity.upper()}][/{sev_color}] {desc}"))

        # Warnings
        warnings = self.review_data.get("warnings", [])
        if warnings:
            widgets.append(Static(f"\n[bold #ff9800]Warnings ({len(warnings)})[/bold #ff9800]"))
            for warning in warnings[:5]:
                widgets.append(Static(f"  [dim]- {warning[:80]}[/dim]"))

        # Stats
        stats = self.review_data.get("stats", {})
        if stats:
            widgets.append(Static(f"\n[bold]Statistics[/bold]"))
            for key, value in stats.items():
                widgets.append(Static(f"  {key}: {value}"))

        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
