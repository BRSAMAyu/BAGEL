"""Evidence Screen — display evidence matrix and weights."""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS


class EvidenceScreen(Screen):
    """Display the evidence matrix: belief-action-feedback alignment."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, evidence_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.evidence_data = evidence_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]Evidence Matrix[/bold]", id="plan_title"),
            VerticalScroll(
                *self._evidence_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _evidence_widgets(self) -> list[Static]:
        matrix = self.filtered_rows()
        focus = self.evidence_data.get("focus_belief")
        if not matrix:
            suffix = f" for {focus}" if focus else ""
            return [Static(f"[dim]No evidence data available{suffix}[/dim]")]

        widgets: list[Static] = []
        title = f"\n[bold]Belief  |  Action  |  Feedback  |  Weight[/bold]"
        if focus:
            title = f"\n[bold]Focused Evidence: {focus}[/bold]\n[bold]Belief  |  Action  |  Feedback  |  Weight[/bold]"
        widgets.append(Static(title))
        widgets.append(Static("[dim]--------+---------+-----------+--------[/dim]"))

        for row in matrix:
            belief = row.get("belief_id", "?")[:12]
            action = row.get("action_id", "?")[:12]
            feedback = row.get("feedback_result", "?")[:10]
            weight = row.get("weight", 0.0)
            color = "#4caf50" if weight > 0.7 else "#ff9800" if weight > 0.3 else "#f44336"
            widgets.append(Static(f"{belief}  | {action} | {feedback:>10} | [{color}]{weight:.2f}[/{color}]"))

        return widgets

    def filtered_rows(self) -> list[dict[str, Any]]:
        matrix = self.evidence_data.get("matrix", [])
        focus = self.evidence_data.get("focus_belief")
        if focus:
            return [row for row in matrix if row.get("belief_id") == focus]
        return list(matrix)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
