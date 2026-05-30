from __future__ import annotations
from textual.widgets import Static
from rich.panel import Panel
from rich.table import Table
from bagel.runtime import BagelRuntime


class EvidenceTable(Static):
    """Visualizes the live Shadow Audit evidence weight matrix in the Textual TUI."""

    def update_matrix(self, runtime: BagelRuntime) -> None:
        fig = getattr(runtime, "latest_fig", None)
        if not fig:
            self.update(Panel("No active FIG store to audit.", title="Live Evidence Matrix", border_style="dim"))
            return

        rows: list[tuple[str, str, str]] = []
        for src, dst, data in fig.graph.edges(data=True):
            edge_type = data.get("edge_type", "?")
            if edge_type in {"contradicts", "falsifies", "observed", "supports", "bridges"}:
                rows.append((str(src)[:14], edge_type, str(dst)[:14]))

        if not rows:
            self.update(Panel("No evidence edges yet.", title="Live Evidence Matrix", border_style="dim"))
            return

        table = Table(expand=True)
        table.add_column("Source", style="cyan")
        table.add_column("Signal", style="yellow")
        table.add_column("Target", style="magenta")
        for src, edge_type, dst in rows[-12:]:
            table.add_row(src, edge_type, dst)
        self.update(Panel(table, title="Live Evidence Matrix", border_style="cyan"))
