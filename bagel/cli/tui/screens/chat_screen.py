from __future__ import annotations
import subprocess
from pathlib import Path
from textual.screen import Screen
from textual.app import ComposeResult
from textual.widgets import Input, Static, Label
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.worker import get_current_worker

from bagel.schemas.task import CodingTask
from bagel.cli.tui.widgets.message_list import MessageList
from bagel.cli.tui.widgets.belief_card import BeliefCard
from bagel.cli.tui.widgets.evidence_table import EvidenceTable
from bagel.cli.tui.widgets.diff_view import DiffView
from bagel.cli.tui.widgets.status_bar import TUIStatusBar
from bagel.cli.tui.css import SCREEN_CSS


def _discover_target_files(root: Path, limit: int = 8, prompt: str = "") -> list[str]:
    from bagel.cli.chat.repl import _discover_target_files as discover

    return discover(root, limit=limit, prompt=prompt)


class ChatScreen(Screen):
    """The central interactive repair console combining prompts, tool outputs, and live auditing."""

    CSS = SCREEN_CSS

    BINDINGS = [
        ("ctrl+s", "switch_session", "Sessions"),
        ("ctrl+c", "cancel_repair", "Cancel"),
        ("ctrl+t", "cycle_mode", "Toggle Mode"),
    ]

    def compose(self) -> ComposeResult:
        yield Horizontal(
            # Left pane: Chat log + input box
            Vertical(
                Label("[bold orange3]BAGEL-Coder Interactive Console[/bold orange3]", id="left_pane_title"),
                MessageList(id="message_list"),
                Input(placeholder="Ask BAGEL to fix a bug or run a task...", id="chat_input"),
                id="left_column"
            ),
            # Right pane: Stacked live status cards
            VerticalScroll(
                BeliefCard(id="belief_card"),
                EvidenceTable(id="evidence_table"),
                DiffView(id="diff_view"),
                id="right_column"
            ),
            id="chat_layout"
        )
        yield TUIStatusBar(id="status_bar")

    def on_mount(self) -> None:
        self.reload_session()
        self.set_interval(1.0, self.update_widgets)
        try:
            self.update_widgets()
        except Exception:
            pass

    def reload_session(self) -> None:
        """Called when a session is switched or initially loaded."""
        msg_list = self.query_one("#message_list", MessageList)
        msg_list.clear_messages()
        msg_list.add_message("assistant", "Hello! I am **BAGEL-Coder**, your ACI-driven autonomous repair assistant. Ask me anything about your project or workspace.")

    def update_widgets(self) -> None:
        """Fetch latest state from BagelRuntime and update right pane cards."""
        app = self.app
        runtime = app.runtime
        
        # 1. Update belief card
        self.query_one("#belief_card", BeliefCard).update_beliefs(runtime)
        
        # 2. Update evidence table
        self.query_one("#evidence_table", EvidenceTable).update_matrix(runtime)
        
        # 3. Update git diff view
        try:
            diff_res = subprocess.run(
                ["git", "diff", "HEAD"],
                cwd=Path.cwd(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            diff_text = diff_res.stdout or ""
        except Exception:
            diff_text = ""
        self.query_one("#diff_view", DiffView).update_diff(diff_text)

        # 4. Update status bar
        mode = app.perm_manager.mode.value
        model = app.cfg.models.get('executor').model if (app.cfg.models.get('executor') and app.cfg.models.get('executor').model) else 'minimax'
        cost = app.session.cost_usd if app.session else 0.0
        tokens = getattr(runtime, "_model_token_total", 0)
        self.query_one("#status_bar", TUIStatusBar).update_status(mode, model, cost, tokens)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        prompt = event.value.strip()
        if not prompt:
            return

        # Clear input box
        event.input.value = ""

        # 1. Add user message
        msg_list = self.query_one("#message_list", MessageList)
        msg_list.add_message("user", prompt)

        # 2. Spin background worker to avoid blocking the TUI event loop
        msg_list.add_message("assistant", "*Executing autonomous local repair loop...*")
        self.run_worker(self.execute_repair_task(prompt), thread=True)

    async def execute_repair_task(self, prompt: str) -> None:
        """Background thread executing the active ACI repair task."""
        app = self.app
        meta = app.runtime.workspace_manager.detect_metadata(Path.cwd())
        test_command = meta.test_commands[0] if meta.test_commands else "python -m pytest -q"
        task = CodingTask(
            name="Interactive Repair Task",
            repo_path=Path.cwd(),
            test_command=test_command,
            description=prompt,
            target_files=_discover_target_files(Path.cwd(), prompt=prompt),
        )

        try:
            # Execute actual repair loop via BagelRuntime
            previous_callback = getattr(app.runtime, "event_callback", None)
            app.runtime.event_callback = self._runtime_event_callback
            try:
                res = app.runtime.run_task(task)
            finally:
                app.runtime.event_callback = previous_callback
            
            # Post final outcome to main thread
            self.app.call_from_thread(self.post_repair_results, res)
        except Exception as e:
            self.app.call_from_thread(self.post_error, f"Error running repair: {e}")

    def _runtime_event_callback(self, event_type: str, payload: dict, actor: str | None = None) -> None:
        if event_type not in {
            "IterationStarted",
            "ToolStepCompleted",
            "ModelRouted",
            "LazyEvaluationTierSelected",
            "FeedbackReceived",
            "BudgetExhausted",
        }:
            return
        self.app.call_from_thread(self.post_runtime_event, event_type, payload, actor)

    def post_runtime_event(self, event_type: str, payload: dict, actor: str | None = None) -> None:
        msg_list = self.query_one("#message_list", MessageList)
        if event_type == "ToolStepCompleted":
            tool = payload.get("tool", "tool")
            status = "ok" if payload.get("success") else "failed"
            summary = str(payload.get("output_summary", ""))[:180]
            msg_list.add_message("assistant", f"`{tool}` {status}: {summary}")
            return
        if event_type == "ModelRouted":
            msg_list.add_message("assistant", f"route `{payload.get('context')}` -> {payload.get('tier')} / {payload.get('selected_model')}")
            return
        if event_type == "LazyEvaluationTierSelected":
            msg_list.add_message("assistant", f"lazy tier {payload.get('tier')} selected; frontier={payload.get('frontier_size')}")
            return
        msg_list.add_message("assistant", f"{actor or 'runtime'}:{event_type}")

    def post_repair_results(self, res) -> None:
        """Main thread callback to render results and refresh dashboard widgets."""
        msg_list = self.query_one("#message_list", MessageList)
        outcome = "✓ Repair completed successfully." if res.success else "✗ Repair failed or timed out."
        
        details = (
            f"**Outcome:** {outcome}\n\n"
            f"**Iterations:** {res.metrics.get('iterations', 0)} / {res.metrics.get('max_iterations', 0)}\n"
            f"**Differentiated Tokens:** {res.metrics.get('token_cost', 0)} tokens mapped across session."
        )
        msg_list.add_message("assistant", details)
        
        # Reload latest metrics to SQLite session
        self.app.session.cost_usd += float(res.metrics.get("iterations", 0)) * 0.005 # approximate
        self.app.session_store.save(self.app.session)

        # Refresh all right-pane dashboard widgets
        self.update_widgets()

    def post_error(self, err_msg: str) -> None:
        msg_list = self.query_one("#message_list", MessageList)
        msg_list.add_message("assistant", f"**System Error:** {err_msg}")
        self.update_widgets()

    def action_switch_session(self) -> None:
        from bagel.cli.tui.screens.session_screen import SessionScreen
        self.app.push_screen(SessionScreen(self.app.session_store))

    def action_cancel_repair(self) -> None:
        self.app.notify("Repair execution intercepted.", severity="warning")

    def action_cycle_mode(self) -> None:
        from bagel.cli.chat.permissions import PermissionMode
        app = self.app
        modes = [PermissionMode.BUILD, PermissionMode.PLAN, PermissionMode.AUTO]
        curr = app.perm_manager.mode
        next_mode = modes[(modes.index(curr) + 1) % len(modes)]
        app.perm_manager.mode = next_mode
        self.app.notify(f"Toggled authorization mode to: {next_mode.value.upper()}")
        self.update_widgets()
