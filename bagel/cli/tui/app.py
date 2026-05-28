from __future__ import annotations
import sys
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button
from textual.containers import Container

from bagel.config.loader import load_config
from bagel.runtime import BagelRuntime
from bagel.cli.chat.session import SessionStore, Session
from bagel.cli.chat.permissions import PermissionManager, PermissionMode
from bagel.cli.config.settings import ConfigSubsystem
from bagel.cli.tui.css import SCREEN_CSS


class HelpScreen(Screen):
    """Help Screen for keyboard shortcuts and command syntax."""

    CSS = SCREEN_CSS

    BINDINGS = [("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        yield Container(
            Static("[bold orange3]BAGEL-Coder Keyboard & Command Reference[/bold orange3]\n", id="title"),
            Static(
                "  [bold cyan]Keyboard Shortcuts:[/bold cyan]\n"
                "    [magenta]Enter[/magenta]          - Submit prompt/command\n"
                "    [magenta]Tab[/magenta]            - Cycle Agent Mode (Build -> Plan -> Auto)\n"
                "    [magenta]Ctrl+S[/magenta]         - Select SQLite Interactive Sessions\n"
                "    [magenta]Ctrl+C[/magenta]         - Intercept/cancel execution\n"
                "    [magenta]Esc[/magenta]            - Back / Cancel modal\n"
                "\n"
                "  [bold cyan]Slash Commands:[/bold cyan]\n"
                "    [magenta]/beliefs[/magenta]      - Display current active FIG beliefs\n"
                "    [magenta]/audit[/magenta]        - Display Shadow Audit evidence weight matrix\n"
                "    [magenta]/diff[/magenta]         - Display git diff patch of active workspace\n"
                "    [magenta]/cost[/magenta]         - Display token counts and dollar cost metrics\n"
                "    [magenta]/help[/magenta]         - Show this help reference\n",
                id="content"
            ),
            Button("Dismiss", variant="primary", id="close_btn"),
            id="help_container"
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close_btn":
            self.app.pop_screen()


class BagelTUIApp(App):
    """Textual TUI for BAGEL-Coder interactive repair sessions."""

    BINDINGS = [
        ("ctrl+h", "show_help", "Help"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def __init__(
        self,
        model_name: str | None = None,
        mode: str = "build",
        continue_last: bool = False,
        resume_picker: bool = False
    ) -> None:
        super().__init__()
        self.cfg_sub = ConfigSubsystem()
        self.cfg = self.cfg_sub.load_config()
        if model_name:
            if "executor" in self.cfg.models:
                self.cfg.models["executor"].model = model_name
                self.cfg.models["executor"].enabled = True

        self.perm_manager = PermissionManager(PermissionMode(mode))
        self.runtime = BagelRuntime(self.cfg, self.perm_manager)
        self.session_store = SessionStore()

        # Session is created in on_mount after screen push to avoid
        # a Textual CSS layout issue with pydantic model attributes
        self.session = None
        if continue_last:
            reconstructed = self.session_store.list_recent(limit=1)
            if reconstructed:
                self.session = reconstructed[0]

    def on_mount(self) -> None:
        self.title = "BAGEL-Coder"
        self.sub_title = f"Agent: [Build] | Model: {self.cfg.models.get('executor').model if (self.cfg.models.get('executor') and self.cfg.models.get('executor').model) else 'minimax'}"

        from bagel.cli.tui.screens.chat_screen import ChatScreen
        self.push_screen(ChatScreen())

        # Defer session assignment to avoid Textual CSS layout conflict
        # during the initial screen composition
        if not self.session:
            import uuid
            self.session = Session(
                session_id=f"run_{uuid.uuid4().hex[:8]}",
                title="TUI Interactive Session",
                workspace_path=str(Path.cwd()),
            )
            self.session_store.save(self.session)

    def action_quit(self) -> None:
        self.exit()

    def action_show_help(self) -> None:
        self.push_screen(HelpScreen())
