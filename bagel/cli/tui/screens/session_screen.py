from __future__ import annotations
from textual.screen import Screen
from textual.app import ComposeResult
from textual.widgets import Label, ListView, ListItem, Button
from textual.containers import Container, Vertical
from bagel.cli.chat.session import SessionStore


class SessionScreen(Screen):
    """Interactive switcher allowing the user to select and load previous SQLite sessions."""

    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def __init__(self, store: SessionStore) -> None:
        super().__init__()
        self.store = store
        self.sessions = self.store.list_recent(limit=20)

    def compose(self) -> ComposeResult:
        list_items = []
        for s in self.sessions:
            list_items.append(
                ListItem(
                    Label(f"[cyan]{s.session_id}[/cyan] | {s.workspace_path} | [yellow]${s.cost_usd:.4f}[/yellow]"),
                    id=s.session_id
                )
            )

        yield Container(
            Vertical(
                Label("[bold orange3]Select Session to Resume[/bold orange3]", id="session_title"),
                ListView(*list_items, id="session_list"),
                Button("Dismiss", variant="error", id="cancel_btn"),
            ),
            id="session_container"
        )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.item and event.item.id:
            for s in self.sessions:
                if s.session_id == event.item.id:
                    self.app.session = s
                    self.app.notify(f"Switched to session: {s.session_id}")
                    # Force chat screen reload if any
                    chat_screen = self.app.get_screen("chat")
                    if chat_screen:
                        chat_screen.reload_session()
                    self.app.pop_screen()
                    break

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel_btn":
            self.app.pop_screen()
