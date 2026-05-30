from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Label, Static

from bagel.cli.chat.permissions import PermissionMode
from bagel.cli.tui.css import SCREEN_CSS


class ApprovalScreen(Screen):
    """Permission-mode surface for approving how autonomous actions run."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        current = self.app.perm_manager.mode.value
        yield Vertical(
            Label("[bold orange3]Approval & Permission Mode[/bold orange3]", id="approval_title"),
            Static(f"Current mode: {current}", id="approval_current"),
            Button("Build", id="mode_build"),
            Button("Plan", id="mode_plan"),
            Button("Auto", id="mode_auto"),
            Button("Bypass", id="mode_bypass"),
            id="approval_screen",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if not event.button.id or not event.button.id.startswith("mode_"):
            return
        mode_name = event.button.id.removeprefix("mode_")
        self.app.perm_manager.mode = PermissionMode(mode_name)
        self.query_one("#approval_current", Static).update(f"Current mode: {mode_name}")
        self.app.notify(f"Permission mode switched to {mode_name.upper()}")
