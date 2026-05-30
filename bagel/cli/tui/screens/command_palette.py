from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Label

from bagel.cli.tui.css import SCREEN_CSS


class CommandPaletteScreen(Screen):
    """Keyboard-reachable command palette for primary TUI surfaces."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    COMMANDS = [
        ("plan", "Plan"),
        ("graph", "Graph"),
        ("tests", "Tests"),
        ("evidence", "Evidence"),
        ("cost", "Cost"),
        ("review", "Review"),
        ("diff", "Diff"),
        ("approval", "Approval"),
    ]

    def compose(self) -> ComposeResult:
        yield Vertical(
            Label("[bold orange3]Command Palette[/bold orange3]", id="palette_title"),
            *[Button(label, id=f"cmd_{screen}") for screen, label in self.COMMANDS],
            id="command_palette",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if not event.button.id or not event.button.id.startswith("cmd_"):
            return
        target = event.button.id.removeprefix("cmd_")
        self.app.pop_screen()
        self.app.push_screen(target)
