from __future__ import annotations
from textual.widgets import Static
from rich.panel import Panel
from rich.table import Table
from rich.box import SIMPLE
from bagel.runtime import BagelRuntime


class BeliefCard(Static):
    """Displays active FIG beliefs and their current lifecycle validation states."""

    def update_beliefs(self, runtime: BagelRuntime) -> None:
        fig = getattr(runtime, "latest_fig", None)
        if not fig:
            self.update(Panel("No active FIG beliefs materialised.", title="FIG Active Beliefs", border_style="dim"))
            return

        beliefs = fig.active_beliefs()
        if not beliefs:
            self.update(Panel("No active beliefs found in current FIG.", title="FIG Active Beliefs", border_style="cyan"))
            return

        table = Table(box=SIMPLE, expand=True)
        table.add_column("Belief ID", style="cyan")
        table.add_column("State", style="magenta")
        table.add_column("Description", style="white")

        # Cycle states with pretty colors
        for b in beliefs:
            state = str(b.state.value).upper()
            color = "green" if "SURVIVED" in state else "yellow" if "CHALLENGED" in state else "red" if "FALSIFIED" in state else "cyan"
            table.add_row(
                b.belief_id,
                f"[{color}]{state}[/{color}]",
                b.description,
            )

        self.update(Panel(table, title="FIG Active Beliefs", border_style="cyan"))
