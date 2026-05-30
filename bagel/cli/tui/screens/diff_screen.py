from __future__ import annotations

import subprocess
from pathlib import Path

from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Label
from textual.containers import Vertical

from bagel.cli.tui.css import SCREEN_CSS
from bagel.cli.tui.widgets.diff_view import DiffView


class DiffScreen(Screen):
    """Full-screen git diff view for the active workspace."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back"), ("r", "refresh_diff", "Refresh")]

    def compose(self) -> ComposeResult:
        yield Vertical(
            Label("[bold orange3]Workspace Diff[/bold orange3]", id="diff_title"),
            DiffView(id="diff_view_full"),
            id="diff_screen",
        )

    def on_mount(self) -> None:
        self.action_refresh_diff()

    def action_refresh_diff(self) -> None:
        try:
            result = subprocess.run(
                ["git", "diff", "HEAD"],
                cwd=Path.cwd(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=10,
            )
            diff_text = result.stdout if result.returncode == 0 else result.stderr
        except Exception as exc:
            diff_text = f"Unable to load git diff: {exc}"
        self.query_one("#diff_view_full", DiffView).update_diff(diff_text)
