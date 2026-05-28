from __future__ import annotations
from textual.widgets import Static
from rich.panel import Panel
from rich.text import Text


class TUIStatusBar(Static):
    """Bottom status bar detailing mode, model, and active token metrics."""

    def update_status(self, mode: str, model: str, cost: float, tokens: int) -> None:
        text = Text.assemble(
            (" MODE: ", "bold white"),
            (f" {mode.upper()} ", "bold reverse green"),
            (" | MODEL: ", "bold white"),
            (f" {model} ", "bold cyan"),
            (" | COST: ", "bold white"),
            (f" ${cost:.4f} ", "bold yellow"),
            (" | TOKENS: ", "bold white"),
            (f" {tokens} ", "bold magenta"),
            (" | Shortcuts: ", "dim"),
            ("Ctrl+H Help  Ctrl+Q Quit  Tab Toggle Mode", "italic yellow"),
        )
        self.update(text)
