from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Input, Label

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
        ("replay", "Replay"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._filtered_commands: list[tuple[str, str]] = self.COMMANDS

    def compose(self) -> ComposeResult:
        yield Vertical(
            Label("[bold orange3]Command Palette[/bold orange3]", id="palette_title"),
            Input(placeholder="Search commands...", id="palette_search"),
            VerticalScroll(
                Vertical(id="command_list"),
                id="command_scroll",
            ),
            id="command_palette",
        )

    def on_mount(self) -> None:
        self._update_command_buttons()

    def _update_command_buttons(self) -> None:
        """Refresh visible command buttons based on current filter."""
        try:
            container = self.query_one("#command_list", Vertical)
        except Exception:
            return
        container.remove_children()
        for screen_id, label in self._filtered_commands:
            container.mount(Button(label, id=f"cmd_{screen_id}"))

    def _filter_commands(self, query: str) -> None:
        """Fuzzy filter commands by query string."""
        if not query:
            self._filtered_commands = self.COMMANDS
        else:
            q = query.lower()
            self._filtered_commands = [
                (sid, label)
                for sid, label in self.COMMANDS
                if q in sid.lower() or q in label.lower()
            ]
        self._update_command_buttons()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "palette_search":
            self._filter_commands(event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if not event.button.id or not event.button.id.startswith("cmd_"):
            return
        target = event.button.id.removeprefix("cmd_")
        self.app.pop_screen()
        self.app.push_screen(target)
