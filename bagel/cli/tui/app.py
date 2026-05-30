from __future__ import annotations
import sys
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button
from textual.containers import Container

from bagel.cli.chat.session import SessionStore, Session
from bagel.cli.chat.permissions import PermissionManager, PermissionMode
from bagel.cli.config.settings import ConfigSubsystem
from bagel.cli.runtime_factory import build_cli_runtime
from bagel.cli.tui.css import SCREEN_CSS
from bagel.cli.tui.screens.approval_screen import ApprovalScreen
from bagel.cli.tui.screens.command_palette import CommandPaletteScreen
from bagel.cli.tui.screens.cost_screen import CostScreen
from bagel.cli.tui.screens.diff_screen import DiffScreen
from bagel.cli.tui.screens.evidence_screen import EvidenceScreen
from bagel.cli.tui.screens.graph_screen import GraphScreen
from bagel.cli.tui.screens.plan_screen import PlanScreen
from bagel.cli.tui.screens.replay_screen import ReplayScreen
from bagel.cli.tui.screens.review_screen import ReviewScreen
from bagel.cli.tui.screens.test_results import ResultsScreen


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
        ("f1", "show_plan", "Plan"),
        ("f2", "show_graph", "Graph"),
        ("f3", "show_tests", "Tests"),
        ("f4", "show_evidence", "Evidence"),
        ("f5", "show_cost", "Cost"),
        ("f6", "show_review", "Review"),
        ("f7", "show_diff", "Diff"),
        ("ctrl+p", "show_palette", "Palette"),
        ("ctrl+a", "show_approval", "Approval"),
        ("ctrl+r", "show_replay", "Replay"),
        ("ctrl+q", "quit", "Quit"),
    ]

    SCREENS = {
        "plan": PlanScreen,
        "graph": GraphScreen,
        "tests": ResultsScreen,
        "evidence": EvidenceScreen,
        "cost": CostScreen,
        "review": ReviewScreen,
        "diff": DiffScreen,
        "palette": CommandPaletteScreen,
        "approval": ApprovalScreen,
        "replay": ReplayScreen,
        "help": HelpScreen,
    }

    def __init__(
        self,
        model_name: str | None = None,
        mode: str = "build",
        continue_last: bool = False,
        resume_picker: bool = False
    ) -> None:
        super().__init__()
        self.cfg_sub = ConfigSubsystem()

        self.perm_manager = PermissionManager(PermissionMode(mode))
        self.cfg, self.runtime = build_cli_runtime(model_name=model_name, permission_manager=self.perm_manager)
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

    def action_show_plan(self) -> None:
        self.push_screen("plan")

    def action_show_graph(self) -> None:
        self.push_screen("graph")

    def action_show_tests(self) -> None:
        self.push_screen("tests")

    def action_show_evidence(self) -> None:
        self.push_screen("evidence")

    def action_show_cost(self) -> None:
        self.push_screen("cost")

    def action_show_review(self) -> None:
        self.push_screen("review")

    def action_show_diff(self) -> None:
        self.push_screen("diff")

    def action_show_palette(self) -> None:
        self.push_screen("palette")

    def action_show_approval(self) -> None:
        self.push_screen("approval")

    def action_show_replay(self) -> None:
        self.push_screen("replay")
