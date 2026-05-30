from __future__ import annotations

from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Container, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Static

from bagel.cli.tui.css import SCREEN_CSS
from bagel.event_store.replay import replay_summary


class ReplayScreen(Screen):
    """Replay summary for the active runtime event store."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back"), ("r", "refresh_replay", "Refresh")]

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold]Live Replay[/bold]", id="replay_title"),
            VerticalScroll(id="replay_body"),
            Button("Refresh", id="refresh_btn"),
            Button("Close", variant="primary", id="close_btn"),
            id="replay_container",
        )

    def on_mount(self) -> None:
        self.action_refresh_replay()

    def _events_path(self) -> Path | None:
        workspace = getattr(getattr(self.app, "runtime", None), "latest_workspace", None)
        if workspace is None:
            return None
        path = workspace.run_dir / "events.sqlite"
        return path if path.exists() else None

    def action_refresh_replay(self) -> None:
        body = self.query_one("#replay_body", VerticalScroll)
        body.remove_children()
        path = self._events_path()
        if path is None:
            body.mount(Static("[dim]No active event store available[/dim]"))
            return
        summary = replay_summary(path)
        body.mount(Static(f"Event store: {path}"))
        for event_type, count in sorted(summary.items()):
            body.mount(Static(f"{event_type}: {count}"))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()
        elif event.button.id == "refresh_btn":
            self.action_refresh_replay()
