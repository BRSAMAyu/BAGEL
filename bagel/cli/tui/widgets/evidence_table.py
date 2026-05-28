from __future__ import annotations
from textual.widgets import Static
from rich.panel import Panel
from bagel.runtime import BagelRuntime
from bagel.cli.display.widgets import EvidenceTableRenderer


class EvidenceTable(Static):
    """Visualizes the live Shadow Audit evidence weight matrix in the Textual TUI."""

    def update_matrix(self, runtime: BagelRuntime) -> None:
        fig = getattr(runtime, "latest_fig", None)
        if not fig:
            self.update(Panel("No active FIG store to audit.", title="Live Evidence Matrix", border_style="dim"))
            return

        matrix = runtime.evidence_builder.build_matrix(fig)
        matrix_dict = matrix.to_dict()
        panel = EvidenceTableRenderer().render(matrix_dict)
        self.update(panel)
