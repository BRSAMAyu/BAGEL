"""Graph Screen — display FIG (Fingerprint Graph) visualization."""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS


class GraphScreen(Screen):
    """Display the FIG graph structure: beliefs, actions, feedback, probes."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, fig_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.fig_data = fig_data or {}

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]FIG Graph[/bold]", id="plan_title"),
            VerticalScroll(
                *self._node_widgets(),
                id="phase_list",
            ),
            Button("Close", variant="primary", id="close_btn"),
            id="plan_container",
        )

    def _node_widgets(self) -> list[Static]:
        nodes = self.fig_data.get("nodes", [])
        if not nodes:
            return [Static("[dim]No FIG data available[/dim]")]

        widgets: list[Static] = []
        # Group by type
        by_type: dict[str, list[dict]] = {}
        for node in nodes:
            ntype = node.get("node_type", "unknown")
            by_type.setdefault(ntype, []).append(node)

        type_colors = {
            "belief": "#4caf50", "action": "#2196f3", "feedback": "#ff9800",
            "probe": "#9c27b0", "attribution": "#00bcd4", "condensed_survivor": "#795548",
        }

        for ntype, nodelist in sorted(by_type.items()):
            color = type_colors.get(ntype, "#757575")
            count = len(nodelist)
            widgets.append(Static(f"\n[bold {color}]{ntype} ({count})[/bold {color}]"))
            for node in nodelist[:10]:  # Limit display
                status = node.get("status", "?")
                nid = node.get("id", "?")[:20]
                if ntype == "belief":
                    widgets.append(Button(f"{nid} status={status}", id=f"belief_{node.get('id', '?')}", variant="default"))
                else:
                    widgets.append(Static(f"  [{color}]{nid}[/{color}] status={status}"))
            if count > 10:
                widgets.append(Static(f"  [dim]... and {count - 10} more[/dim]"))

        return widgets

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
        elif event.button.id and event.button.id.startswith("belief_"):
            self.open_evidence_for_belief(event.button.id.removeprefix("belief_"))

    def open_evidence_for_belief(self, belief_id: str) -> None:
        """Open the evidence screen focused on a belief selected in the graph."""
        from bagel.cli.tui.screens.evidence_screen import EvidenceScreen

        self.app.push_screen(EvidenceScreen({"focus_belief": belief_id, **self.fig_data}))
