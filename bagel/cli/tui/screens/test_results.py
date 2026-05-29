"""Test Screen — display test results and coverage."""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS


class ResultsScreen(Screen):
    """Display test execution results."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, test_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.test_data = test_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]Test Results[/bold]", id="plan_title"),
            VerticalScroll(
                *self._test_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _test_widgets(self) -> list[Static]:
        results = self.test_data.get("test_results", [])
        if not results:
            return [Static("[dim]No test results available[/dim]")]

        widgets: list[Static] = []
        passed = sum(1 for t in results if t.get("passed"))
        total = len(results)
        rate = passed / total if total > 0 else 0.0

        color = "#4caf50" if rate >= 0.8 else "#ff9800" if rate >= 0.5 else "#f44336"
        widgets.append(Static(f"\n[bold {color}]Pass Rate: {passed}/{total} ({rate:.0%})[/bold {color}]"))

        for test in results:
            name = test.get("name", "unknown")
            if test.get("passed"):
                widgets.append(Static(f"  [#4caf50]+ PASS[/#4caf50] {name}"))
            else:
                error = test.get("error", "")
                widgets.append(Static(f"  [#f44336]x FAIL[/#f44336] {name}" + (f" — {error[:60]}" if error else "")))

        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
