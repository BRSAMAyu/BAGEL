"""Cost Screen — display token costs and budget tracking."""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS


class CostScreen(Screen):
    """Display token usage, costs, and budget allocation."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, cost_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.cost_data = cost_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]Cost & Budget[/bold]", id="plan_title"),
            VerticalScroll(
                *self._cost_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _cost_widgets(self) -> list[Static]:
        if not self.cost_data:
            return [Static("[dim]No cost data available[/dim]")]

        widgets: list[Static] = []

        # Token usage
        tokens_in = self.cost_data.get("tokens_in", 0)
        tokens_out = self.cost_data.get("tokens_out", 0)
        total = tokens_in + tokens_out
        widgets.append(Static(f"\n[bold]Token Usage[/bold]"))
        widgets.append(Static(f"  Input:  {tokens_in:,}"))
        widgets.append(Static(f"  Output: {tokens_out:,}"))
        widgets.append(Static(f"  Total:  {total:,}"))

        # Cost
        cost_usd = self.cost_data.get("cost_usd", 0.0)
        budget_usd = self.cost_data.get("budget_usd", 0.0)
        widgets.append(Static(f"\n[bold]Cost[/bold]"))
        widgets.append(Static(f"  Spent:  ${cost_usd:.4f}"))
        if budget_usd > 0:
            remaining = budget_usd - cost_usd
            pct = cost_usd / budget_usd
            color = "#4caf50" if pct < 0.5 else "#ff9800" if pct < 0.8 else "#f44336"
            widgets.append(Static(f"  Budget: ${budget_usd:.4f} [{color}]({pct:.0%} used)[/{color}]"))
            widgets.append(Static(f"  Remain: ${remaining:.4f}"))

        # By role breakdown
        by_role = self.cost_data.get("by_role", {})
        if by_role:
            widgets.append(Static(f"\n[bold]By Role[/bold]"))
            for role, cost in sorted(by_role.items()):
                widgets.append(Static(f"  {role}: ${cost:.4f}"))

        # Tool calls
        tool_calls = self.cost_data.get("tool_call_count", 0)
        if tool_calls:
            widgets.append(Static(f"\n  Tool calls: {tool_calls}"))

        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
