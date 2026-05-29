"""Plan Screen — display Genesis mission plan and phase progress."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Header, Static

from bagel.cli.tui.css import SCREEN_CSS


PLAN_CSS = SCREEN_CSS + """
#plan_container {
    padding: 1 2;
    height: 1fr;
}
#plan_title {
    text-align: center;
    margin-bottom: 1;
    color: #ff9800;
}
#phase_list {
    height: 1fr;
    border: tall #444;
    padding: 1;
}
.phase-item {
    margin: 0 0 1 0;
    padding: 0 1;
}
.phase-completed {
    color: #4caf50;
}
.phase-running {
    color: #ff9800;
}
.phase-pending {
    color: #757575;
}
.phase-failed {
    color: #f44336;
}
"""


class PlanScreen(Screen):
    """Display the Genesis mission plan with phase status."""

    CSS = PLAN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, progress_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.progress_data = progress_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]BAGEL Genesis — Mission Plan[/bold]", id="plan_title"),
            VerticalScroll(
                *self._phase_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _phase_widgets(self) -> list[Static]:
        phases = self.progress_data.get("phases", [])
        if not phases:
            default_phases = [
                ("vision_intake", "Vision Intake", "pending"),
                ("constitution", "Vision Constitution", "pending"),
                ("skeleton", "Skeleton Era", "pending"),
                ("value_slices", "Value Slice Filling", "pending"),
                ("release", "Release Candidate", "pending"),
            ]
            phases = [{"id": pid, "name": name, "status": status} for pid, name, status in default_phases]

        widgets: list[Static] = []
        for phase in phases:
            status = phase.get("status", "pending")
            name = phase.get("name", phase.get("id", "?"))
            icon = {"completed": "+", "running": ">", "pending": "o", "failed": "x", "skipped": "-"}.get(status, "?")
            css_class = f"phase-{status}"
            widgets.append(Static(
                f"[{css_class}]{icon} {name} ({status})[/{css_class}]",
                classes="phase-item",
            ))
        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
