from __future__ import annotations
import sys
import time
import subprocess
from pathlib import Path
from typing import Any

from rich.console import Console, Group
from rich.prompt import Prompt
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.box import ROUNDED, DOUBLE
from rich.live import Live
from rich.spinner import Spinner

from bagel.schemas.task import CodingTask
from bagel.cli.chat.session import Session, SessionStore, ChatMessageItem
from bagel.cli.chat.permissions import PermissionManager, PermissionMode
from bagel.cli.chat.commands import SlashCommandRegistry, setup_default_commands
from bagel.cli.config.settings import ConfigSubsystem
from bagel.cli.runtime_factory import build_cli_runtime
from bagel.cli.display.widgets import (
    BeliefCardRenderer,
    EvidenceTableRenderer,
    AttributionFlowRenderer,
    DiffViewRenderer,
)
from bagel.workflow import (
    load_workflow_policy,
    workflow_context_for_prompt,
    workflow_experience_contract,
    workflow_policy_to_yaml,
)
from bagel.runtime.status_view import RunStatusReducer


def _discover_target_files(root: Path, limit: int = 8, prompt: str = "") -> list[str]:
    """Return likely source files for an interactive repair, using prompt for relevance."""
    ignored_parts = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "runs"}
    # Only exclude tests when prompt doesn't mention them
    if not prompt or "test" not in prompt.lower():
        ignored_parts.add("tests")
    candidates: list[Path] = []
    seen: set[Path] = set()
    for pattern in ("*.py", "src/**/*.py", "bagel/**/*.py"):
        for path in root.glob(pattern):
            if not path.is_file():
                continue
            rel = path.relative_to(root)
            if any(part in ignored_parts for part in rel.parts):
                continue
            if rel not in seen:
                candidates.append(rel)
                seen.add(rel)

    # If prompt has keywords, prioritize files whose paths or content match
    if prompt:
        import re
        prompt_words = {
            w for w in re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}", prompt.lower())
            if w not in {"the", "and", "for", "with", "from", "this", "that", "bug", "fix"}
        }
        scored: list[tuple[int, str, Path]] = []
        for original_index, path in enumerate(candidates):
            path_str = str(path).lower()
            score = sum(5 for w in prompt_words if w in path_str)
            # Light content scan: check first 500 chars for keyword match
            try:
                content = (root / path).read_text(encoding="utf-8", errors="replace")[:2000].lower()
                score += sum(1 for w in prompt_words if w in content)
            except OSError:
                pass
            # Negative score sorts relevant files first; original index preserves
            # deterministic discovery order among equal scores.
            scored.append((-score, f"{original_index:06d}:{path}", path))
        scored.sort()
        candidates = [p for _, _, p in scored]

    return [str(path) for path in candidates[:limit]]


class REPLChatApp:
    """Core interactive REPL terminal loop matching Claude Code style UX standards."""

    def __init__(self, model_name: str | None = None, mode: str = "build") -> None:
        self.console = Console()
        self.cfg_sub = ConfigSubsystem()

        self.perm_manager = PermissionManager(PermissionMode(mode))
        self.cfg, self.runtime = build_cli_runtime(model_name=model_name, permission_manager=self.perm_manager)
        self.session_store = SessionStore()

        # Reconstruct session or create new
        import uuid
        self.session = Session(
            session_id=f"run_{uuid.uuid4().hex[:8]}",
            title="Interactive Repair Session",
            workspace_path=str(Path.cwd()),
        )
        self.session_store.save(self.session)
        self.workflow_policy = load_workflow_policy(Path.cwd())
        self._workflow_context = workflow_context_for_prompt(self.workflow_policy)
        self._workflow_experience = workflow_experience_contract(self.workflow_policy)
        self._status_reducer = RunStatusReducer()
        self._active_status_run_id: str | None = None

        self.slash_registry = SlashCommandRegistry()
        setup_default_commands(self.slash_registry, self)

        # For undo/redo actions
        self._last_undone_patch: str | None = None

        # Conversation history as dicts for /compact support
        self._messages: list[dict[str, str]] = []

        # Load Genesis MPD context for long-running mission awareness
        self._genesis_mpd: str | None = None
        self._load_genesis_mpd()

        # Inactivity timer and session busy variables
        self._is_session_busy = False
        self._last_activity = time.time()
        self._audit_triggered = False
        self._start_inactivity_timer()

    def _load_genesis_mpd(self) -> None:
        """Load .bagel/progress.md as context for session awareness."""
        progress_path = Path.cwd() / ".bagel" / "progress.md"
        if progress_path.exists():
            try:
                content = progress_path.read_text(encoding="utf-8")
                self._genesis_mpd = content
                self.console.print("[dim]Loaded Genesis progress context from .bagel/progress.md[/dim]")
            except Exception:
                self._genesis_mpd = None

    def start(self) -> None:
        import platform
        import subprocess
        if platform.system() == "Windows":
            try:
                subprocess.run(["chcp", "65001"], shell=True, capture_output=True, text=True)
            except Exception:
                pass

        self.console.print(
            Panel(
                Text.assemble(
                    ("BAGEL-Coder Terminal Chat REPL  ", "bold orange3"),
                    (f"|  Model: {self.cfg.models.get('executor').model if (self.cfg.models.get('executor') and self.cfg.models.get('executor').model) else 'minimax'}  ", "cyan"),
                    (f"|  Mode: {self.perm_manager.mode.value.upper()}  ", "bold green"),
                    (f"|  Surface: {self.workflow_policy.experience.surface_for_mode(self.workflow_policy.autonomy.default_mode)}  ", "magenta"),
                    ("\nType /help to see slash commands, or type prompt directly to run local repair.", "dim")
                ),
                border_style="orange3",
                padding=(1, 2)
            )
        )

        while True:
            try:
                self._last_activity = time.time()
                self._audit_triggered = False
                user_input = Prompt.ask(f"\n[bold cyan]BAGEL ({self.perm_manager.mode.value})[/bold cyan] > ").strip()
                self._last_activity = time.time()
                self._audit_triggered = False
                if not user_input:
                    continue

                if user_input.lower() in {"exit", "quit"}:
                    self.console.print("[dim]Exiting BAGEL. See you next time![/dim]")
                    break

                # Handle Slash commands
                if user_input.startswith("/"):
                    res = self.slash_registry.dispatch(user_input)
                    if res:
                        self.console.print(res)
                    continue

                # Normal prompt task run
                self._run_prompt_task(user_input)

            except KeyboardInterrupt:
                self.console.print("\n[dim]Operation cancelled. Press Ctrl+D or type 'exit' to quit.[/dim]")
            except EOFError:
                self.console.print("\n[dim]EOF received. Exiting BAGEL.[/dim]")
                break
            except Exception as e:
                self.console.print(f"[bold red]Unexpected error in loop: {e}[/bold red]")

    def _run_prompt_task(self, prompt_text: str) -> None:
        self._is_session_busy = True
        try:
            executor_model = "unknown"
            mode_value = "build"
            cfg = getattr(self, "cfg", None)
            if cfg is not None and getattr(cfg, "models", None):
                executor_cfg = cfg.models.get("executor")
                if executor_cfg and executor_cfg.model:
                    executor_model = executor_cfg.model
            perm_manager = getattr(self, "perm_manager", None)
            if perm_manager is not None and getattr(perm_manager, "mode", None) is not None:
                mode_value = perm_manager.mode.value
            self._active_status_run_id = f"session:{self.session.session_id}"
            self._status_reducer = RunStatusReducer()
            self._status_reducer.append(
                {
                    "event_type": "RunStarted",
                    "payload": {
                        "run_id": self._active_status_run_id,
                        "task_id": "interactive-repair",
                        "model": executor_model,
                        "mode": mode_value,
                    },
                }
            )
            self._status_reducer.append(
                {
                    "event_type": "GoalUpdated",
                    "payload": {
                        "run_id": self._active_status_run_id,
                        "goal": prompt_text,
                        "phase": "running",
                        "next_action": "plan_next_step",
                    },
                }
            )
            self.session.messages.append(ChatMessageItem(role="user", content=prompt_text))
            self._messages.append({"role": "user", "content": prompt_text})
            self.session_store.save(self.session)

            self.console.print("\n[bold orange3]◐ BAGEL-Coder: Initializing Workspace Repair Pipeline...[/bold orange3]")

            # 1. Detect project metadata
            meta = self.runtime.workspace_manager.detect_metadata(Path.cwd())
            test_cmd = meta.test_commands[0] if meta.test_commands else "python -m pytest -q"
            target_files = _discover_target_files(Path.cwd(), prompt=prompt_text)

            # 2. Build real CodingTask
            session_context = self._recent_session_context()
            task = CodingTask(
                name="Interactive TUI Repair",
                repo_path=Path.cwd(),
                test_command=test_cmd,
                description=prompt_text,
                target_files=target_files,
                metadata={
                    "session_history": session_context,
                    "genesis_mpd": self._genesis_mpd or "",
                    "workflow_policy": self.workflow_policy.to_runtime_metadata(),
                    "workflow_context": self._workflow_context,
                },
            )

            # 3. Execute real BagelRuntime
            self.console.print(f"[bold cyan]🔍 Auto-detected Test Command:[/bold cyan] [magenta]{test_cmd}[/magenta]")
            self.console.print(f"[bold cyan]🎯 Targeted Workspace Files:[/bold cyan] {target_files}")
            self.console.print("[bold yellow]🚀 Running agent task execution matrix...[/bold yellow]\n")

            previous_callback = getattr(self.runtime, "event_callback", None)
            self.runtime.event_callback = self._stream_runtime_event
            try:
                result = self.runtime.run_task(task)
            finally:
                self.runtime.event_callback = previous_callback
            
            # Print success/failure outcomes
            if result.success:
                self.console.print("\n[bold green]✓ Task successfully resolved by BAGEL-Coder![/bold green]")
                self._status_reducer.append(
                    {"event_type": "RunSucceeded", "payload": {"run_id": self._active_status_run_id, "reason": "task_succeeded"}}
                )
            else:
                self.console.print("\n[bold red]✗ Repair failed. Maximum iterations reached or budget exhausted.[/bold red]")
                self._status_reducer.append(
                    {
                        "event_type": "RunFailed",
                        "payload": {
                            "run_id": self._active_status_run_id,
                            "error_type": "RepairFailed",
                            "error_msg": "runtime_reported_failure",
                        },
                    }
                )

            # 4. Display live structures
            self.console.print("\n[bold yellow]📋 Active beliefs committed to FIG:[/bold yellow]")
            self._display_active_beliefs()

            self.console.print("\n[bold yellow]🛡️ Shadow Audit Live Evidence Matrix:[/bold yellow]")
            self._display_audit_status()

            if result.final_patch:
                self.console.print("\n[bold yellow]🔧 Final Generated Repair Diff Patch:[/bold yellow]")
                self._display_workspace_diff()

            # Save session progress
            self.session.cost_usd += result.metrics.get("model_cost_usd", 0.0)
            self._status_reducer.append(
                {
                    "event_type": "CostUpdated",
                    "payload": {
                        "run_id": self._active_status_run_id,
                        "cost_used": self.session.cost_usd,
                    },
                }
            )
            res_msg = f"Task completed. Success: {result.success}."
            self.session.messages.append(ChatMessageItem(role="assistant", content=res_msg))
            self._messages.append({"role": "assistant", "content": res_msg})
            self.session_store.save(self.session)

        except Exception as e:
            self.console.print(f"[bold red]Error running active task: {e}[/bold red]")
        finally:
            self._is_session_busy = False
            self._last_activity = time.time()
            self._audit_triggered = False

    def _recent_session_context(self, limit: int = 8) -> str:
        """Compact recent conversation turns for prompt-context injection."""
        recent = self.session.messages[-limit:]
        lines: list[str] = []
        for msg in recent:
            content = msg.content.strip().replace("\n", " ")
            if len(content) > 500:
                content = content[:497] + "..."
            lines.append(f"{msg.role}: {content}")
        return "\n".join(lines)

    def _stream_runtime_event(self, event_type: str, payload: dict[str, Any], actor: str | None = None) -> None:
        """Render step-level runtime progress while the synchronous task is running."""
        run_id = self._active_status_run_id
        if run_id:
            mapped = self._map_runtime_event_to_status(event_type, payload, run_id)
            if mapped is not None:
                self._status_reducer.append(mapped)

        if event_type in {"IterationStarted", "BudgetExhausted", "AutomaticRollbackExecuted"}:
            self.console.print(f"[dim]{actor or 'runtime'}:{event_type} {payload}[/dim]")
        elif event_type == "ToolStepCompleted":
            tool = payload.get("tool", "tool")
            ok = "✓" if payload.get("success") else "✗"
            summary = str(payload.get("output_summary", "")).strip()
            if len(summary) > 160:
                summary = summary[:157] + "..."
            self.console.print(f"[dim]{ok} tool {tool}: {summary}[/dim]")
        elif event_type in {"ActionRegenerated", "ActionProposed", "FeedbackReceived"}:
            self.console.print(f"[dim]{actor or 'runtime'}:{event_type}[/dim]")

    def _map_runtime_event_to_status(self, event_type: str, payload: dict[str, Any], run_id: str) -> dict[str, Any] | None:
        if event_type == "IterationStarted":
            return {
                "event_type": "GoalUpdated",
                "payload": {
                    "run_id": run_id,
                    "phase": "iteration",
                    "next_action": f"iteration_{payload.get('iteration', '?')}",
                },
            }
        if event_type == "ToolStepCompleted":
            return {
                "event_type": "ToolFinished",
                "payload": {
                    "run_id": run_id,
                    "tool_name": payload.get("tool", "tool"),
                    "success": bool(payload.get("success", False)),
                },
            }
        if event_type == "ActionProposed":
            return {
                "event_type": "ToolStarted",
                "payload": {"run_id": run_id, "tool_name": "propose_action"},
            }
        if event_type == "ActionRegenerated":
            return {
                "event_type": "GoalUpdated",
                "payload": {"run_id": run_id, "phase": "recovery", "next_action": "regenerate_action"},
            }
        if event_type == "FeedbackReceived":
            result = str(payload.get("result", "")).strip().lower()
            if result == "passed":
                return {
                    "event_type": "TestPassed",
                    "payload": {"run_id": run_id, "command": "task_tests"},
                }
            return {
                "event_type": "TestFailed",
                "payload": {
                    "run_id": run_id,
                    "command": "task_tests",
                    "failure_summary": str(payload.get("observed_summary", result or "failed")),
                },
            }
        if event_type == "AutomaticRollbackExecuted":
            return {
                "event_type": "PatchRolledBack",
                "payload": {"run_id": run_id, "reason": "automatic_safe_revision"},
            }
        if event_type == "BudgetExhausted":
            return {
                "event_type": "RunBlocked",
                "payload": {
                    "run_id": run_id,
                    "reason": str(payload.get("reason", "budget_exhausted")),
                    "blocked_on": "user_or_budget_adjustment",
                },
            }
        return None

    # ------------------------------------------------------------------
    # Slash Command Handlers
    # ------------------------------------------------------------------

    def _undo_last_action(self) -> str:
        workspace = getattr(self.runtime, "latest_workspace", None)
        if not workspace:
            return "Error: No active workspace available to revert changes."

        # Get active patch before undoing
        res_diff = subprocess.run(["git", "diff"], cwd=workspace.root, stdout=subprocess.PIPE, text=True)
        if not res_diff.stdout.strip():
            return "No modification changes found in workspace to undo."

        # Save current diff for potential redo
        self._last_undone_patch = res_diff.stdout

        # Check if user has made external modifications since last checkpoint
        res_status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=workspace.root, stdout=subprocess.PIPE, text=True,
        )
        modified_files = res_status.stdout.strip().split("\n") if res_status.stdout.strip() else []

        # Stash changes (safe, non-destructive) instead of git checkout .
        res_stash = subprocess.run(
            ["git", "stash", "push", "-m", "bagel-undo-checkpoint"],
            cwd=workspace.root, capture_output=True, text=True,
        )
        if res_stash.returncode != 0:
            return f"Error stashing changes: {res_stash.stderr}"

        file_count = len([f for f in modified_files if f.strip()])
        return f"[bold green]✓ Reverted {file_count} file(s) via stash. Use /redo to restore.[/bold green]"

    def _redo_last_action(self) -> str:
        workspace = getattr(self.runtime, "latest_workspace", None)
        if not workspace:
            return "Error: No active workspace available."

        # Find the BAGEL undo stash by message tag
        res_list = subprocess.run(
            ["git", "stash", "list"],
            cwd=workspace.root, capture_output=True, text=True,
        )
        target_stash = None
        for line in res_list.stdout.strip().splitlines():
            if "bagel-undo-checkpoint" in line:
                target_stash = line.split(":")[0]
                break

        if not target_stash:
            return "No BAGEL undo stash found to redo."

        # Pop the specific BAGEL stash
        res = subprocess.run(
            ["git", "stash", "pop", target_stash],
            cwd=workspace.root, capture_output=True, text=True,
        )
        if res.returncode != 0:
            return f"Error restoring stash: {res.stderr}"

        self._last_undone_patch = None
        return "[bold green]✓ Restored previously undone changes from stash.[/bold green]"

    def _display_workspace_diff(self) -> str:
        workspace = getattr(self.runtime, "latest_workspace", None)
        if not workspace:
            self.console.print("[yellow]No active workspace snapshot available.[/yellow]")
            return ""
        
        res = subprocess.run(["git", "diff"], cwd=workspace.root, stdout=subprocess.PIPE, text=True)
        diff_text = res.stdout or ""
        diff_view = DiffViewRenderer().render(diff_text)
        self.console.print(diff_view)
        return ""

    def _display_session_status(self) -> str:
        exp = self.workflow_policy.experience
        mode = self.workflow_policy.autonomy.default_mode
        status_contract = self._build_status_contract()
        lines = [
            f"[bold cyan]Session ID:[/bold cyan] {self.session.session_id}",
            f"[bold cyan]Workflow:[/bold cyan] {self.workflow_policy.name}",
            f"[bold cyan]Mode/Surface:[/bold cyan] {mode} / {exp.surface_for_mode(mode)}",
            f"[bold cyan]Authorization Mode:[/bold cyan] {self.perm_manager.mode.value}",
        ]
        for key in exp.always_show:
            value = status_contract.get(key)
            if value is None:
                continue
            label = key.replace("_", " ").title()
            lines.append(f"[bold cyan]{label}:[/bold cyan] {value}")
        lines.append(
            f"[bold cyan]Display Policy:[/bold cyan] noise={exp.noise_budget}; "
            f"debate={exp.debate_mode}; raw_logs_collapsed={exp.raw_log_collapse}"
        )
        self.console.print(Panel("\n".join(lines), title="Session Overview", border_style="cyan"))
        return ""

    def _build_status_contract(self) -> dict[str, str]:
        reducer = getattr(self, "_status_reducer", None)
        run_id = getattr(self, "_active_status_run_id", None)
        if reducer is not None:
            try:
                view = reducer.reduce(run_id=run_id)
                return {
                    "current_goal": view.goal or self._current_goal(),
                    "current_phase": view.phase or self._current_phase(),
                    "next_action": view.next_action or self._next_action(),
                    "risk_level": view.risk_level or self._risk_level(),
                    "verification_state": view.verification_state or self._verification_state(),
                    "cost_budget": (
                        f"${view.cost_used:.4f} / ${view.cost_budget:.4f}"
                        if view.cost_budget is not None
                        else f"${view.cost_used:.4f} spent"
                    ),
                    "rollback_state": view.rollback_state or self._rollback_state(),
                }
            except Exception:
                pass
        return {
            "current_goal": self._current_goal(),
            "current_phase": self._current_phase(),
            "next_action": self._next_action(),
            "risk_level": self._risk_level(),
            "verification_state": self._verification_state(),
            "cost_budget": f"${self.session.cost_usd:.4f} spent",
            "rollback_state": self._rollback_state(),
        }

    def _current_goal(self) -> str:
        for message in reversed(self.session.messages):
            if message.role != "user":
                continue
            content = message.content.strip().replace("\n", " ")
            if not content:
                continue
            return content if len(content) <= 120 else f"{content[:117]}..."
        return "Awaiting first goal"

    def _current_phase(self) -> str:
        if self._is_session_busy:
            return "executing_task"
        if self._genesis_mpd:
            for line in self._genesis_mpd.splitlines():
                if "Current Phase" in line and ":" in line:
                    phase = line.split(":", 1)[1].strip()
                    if phase:
                        return f"genesis/{phase}"
        return f"interactive/{self.perm_manager.mode.value}"

    def _next_action(self) -> str:
        if self._is_session_busy:
            return "Continue current execution"
        if self.session.messages and self.session.messages[-1].role == "user":
            return "Execute latest user request"
        return "Await next user request"

    def _risk_level(self) -> str:
        default_risk = {
            "vibe": "low",
            "agentic": "medium",
            "yolo_safe": "high",
        }[self.workflow_policy.autonomy.default_mode]
        if self.perm_manager.mode.value == "bypass":
            return "high (bypass mode)"
        if self.perm_manager.mode.value == "auto" and default_risk == "low":
            return "medium"
        return default_risk

    def _verification_state(self) -> str:
        if self._is_session_busy:
            return "running"
        for message in reversed(self.session.messages):
            if message.role != "assistant":
                continue
            if "Success: True" in message.content:
                return "last_run_passed"
            if "Success: False" in message.content:
                return "last_run_failed"
        return "pending"

    def _rollback_state(self) -> str:
        workspace = getattr(self.runtime, "latest_workspace", None)
        if not workspace:
            return "no_workspace_snapshot"
        res = subprocess.run(
            ["git", "diff", "--quiet"],
            cwd=workspace.root,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return "clean"
        return "undo_ready"

    def _display_active_beliefs(self) -> str:
        fig = getattr(self.runtime, "latest_fig", None)
        if not fig or not fig.active_beliefs():
            self.console.print("[yellow]No active beliefs recorded in the current session FIGStore.[/yellow]")
            return ""
        
        for b in fig.active_beliefs():
            card = BeliefCardRenderer().render(b.model_dump(mode="json"))
            self.console.print(card)
        return ""

    def _display_audit_status(self) -> str:
        fig = getattr(self.runtime, "latest_fig", None)
        if not fig:
            self.console.print("[yellow]No shadow audit data available for the current session.[/yellow]")
            return ""

        # Show FIG belief summary as a safe fallback — the full evidence
        # matrix requires an active shadow graph and feedback node which are
        # not readily available at display time.
        beliefs = fig.active_beliefs() if hasattr(fig, "active_beliefs") else []
        if beliefs:
            self.console.print(f"[cyan]FIG belief summary:[/cyan] {len(beliefs)} active belief(s)")
            for b in beliefs:
                card = BeliefCardRenderer().render(b.model_dump(mode="json"))
                self.console.print(card)
        else:
            self.console.print("[dim]No active beliefs in current FIG.[/dim]")

        self.console.print(
            "[dim]Full evidence matrix requires active shadow graph and feedback data. "
            "Use /beliefs for detailed belief inspection.[/dim]"
        )
        return ""

    def _display_probes_list(self) -> str:
        fig = getattr(self.runtime, "latest_fig", None)
        if not fig:
            return "No probes have been executed in this session."
        
        probes = [n for n in fig.graph.nodes if n.startswith("PROBE_")]
        if not probes:
            return "No probe nodes found in FIG."
        
        lines = []
        for p in probes:
            payload = fig.graph.nodes[p].get("payload", {})
            lines.append(f"- [bold cyan]{p}:[/bold cyan] Claim: {payload.get('claim', 'None')} | Signal: {payload.get('signal_quality', 'Unknown')}")
        return "\n".join(lines)

    def _display_graph_details(self) -> str:
        fig = getattr(self.runtime, "latest_fig", None)
        if not fig:
            return "No active session graph materialised."
        
        nodes = len(fig.graph.nodes)
        edges = len(fig.graph.edges)
        return f"FIG Store Topology Summary: nodes={nodes}, edges={edges}, version={fig.version}"

    def _switch_model(self, name: str) -> str:
        if not name:
            return f"Current default executor model: {self.cfg.models.get('executor').model if (self.cfg.models.get('executor') and self.cfg.models.get('executor').model) else 'minimax'}"
        
        if "executor" in self.cfg.models:
            self.cfg.models["executor"].model = name
            self.cfg_sub.set_key("models.executor.model", name, "global")
            return f"[bold green]✓ Switched default coding executor model to: {name}[/bold green]"
        return "Error updating model configuration."

    def _switch_mode(self, mode_name: str) -> str:
        if not mode_name:
            return f"Current authorization mode: {self.perm_manager.mode.value}"
        
        try:
            new_mode = PermissionMode(mode_name.strip().lower())
            self.perm_manager.mode = new_mode
            return f"[bold green]✓ Switched authorization mode to: {new_mode.value.upper()}[/bold green]"
        except ValueError:
            return f"Error: Invalid mode '{mode_name}'. Select from: build, plan, auto, bypass."

    def _switch_theme(self, name: str) -> str:
        if not name:
            theme_name = self.cfg_sub.get_key("theme", "bagel-dark")
            return f"Current active theme: {theme_name}"
        from bagel.cli.themes import THEMES
        if name in THEMES:
            self.cfg_sub.set_key("theme", name, "global")
            return f"[bold green]✓ TUI / REPL theme switched to '{name}' successfully.[/bold green]"
        available = ", ".join(THEMES.keys())
        return f"Error: Invalid theme '{name}'. Available themes: {available}"

    def _display_cost(self) -> str:
        lines = [f"Session Cost: [bold yellow]${self.session.cost_usd:.4f}[/bold yellow] USD"]

        # Append detailed cost breakdown from MetricsCollector
        try:
            from bagel.runtime.observability import get_metrics_collector
            collector = get_metrics_collector()
            cost_report = collector.get_cost_report()
            if cost_report["tasks"]:
                lines.append(f"Tasks completed: {cost_report['tasks']}")
                lines.append(f"Total cost: ${cost_report['total_cost_usd']:.4f}")
                lines.append(f"Average per task: ${cost_report['avg_per_task']:.4f}")
                if cost_report.get("avg_tokens_per_task"):
                    lines.append(f"Average tokens/task: {cost_report['avg_tokens_per_task']:,}")
        except Exception:
            pass

        return "\n".join(lines)

    def _display_inspect_report(self) -> str:
        """Full observability report from MetricsCollector."""
        try:
            from bagel.runtime.observability import get_metrics_collector
            collector = get_metrics_collector()
            return collector.format_report()
        except Exception as e:
            return f"Error generating observability report: {e}"

    def _display_usage(self) -> str:
        gateway = getattr(self.runtime, "model_gateway", None)
        ledger = getattr(gateway, "ledger", None)
        if ledger:
            total_tokens = ledger.total_tokens_in + ledger.total_tokens_out
            return f"Differentiated Token Metrics: {total_tokens} tokens mapped across session."
        return f"Differentiated Token Metrics: {getattr(self.runtime, '_model_token_total', 0)} tokens mapped across session."

    def _list_history(self) -> str:
        sessions = self.session_store.list_recent(limit=20)
        if not sessions:
            return "No past session history logs found."
        
        table = Table(title="Past Interactive Session History Log", box=ROUNDED)
        table.add_column("Session ID", style="cyan")
        table.add_column("Workspace", style="magenta")
        table.add_column("Cost (USD)", style="yellow")
        for s in sessions:
            table.add_row(s.session_id, s.workspace_path, f"${s.cost_usd:.3f}")
        self.console.print(table)
        return ""

    def _export_session(self, path_str: str) -> str:
        if not path_str:
            path_str = f"session_transcript_{self.session.session_id}.md"
        
        out_path = Path(path_str)
        lines = [f"# BAGEL-Coder Session Transcript: {self.session.session_id}\n"]
        for msg in self.session.messages:
            lines.append(f"### **{msg.role.upper()}** ({msg.timestamp}):")
            lines.append(f"{msg.content}\n")
            
        out_path.write_text("\n".join(lines), encoding="utf-8")
        return f"[bold green]✓ Transcript exported to: {out_path.resolve()}[/bold green]"

    def _save_session(self) -> str:
        self.session_store.save(self.session)
        return f"[bold green]✓ Session successfully persisted to sharing database.[/bold green]"

    def _resume_session(self, session_id: str) -> str:
        if not session_id:
            return "Error: Please specify the session_id to resume."
        
        res = self.session_store.load(session_id)
        if not res:
            return f"Error: Session '{session_id}' not found."
        
        self.session = res

        lines = [f"[bold green]✓ Resumed session: {session_id}[/bold green]"]
        try:
            from bagel.runtime.checkpoints import CheckpointManager
            ckpt_dir = Path.cwd() / ".bagel" / "checkpoints"
            if ckpt_dir.exists():
                mgr = CheckpointManager(ckpt_dir, run_id=session_id)
                latest = mgr.latest()
                if latest:
                    lines.append(f"  Checkpoint at turn {latest.turn_number}, tokens: {latest.total_tokens:,}")
        except Exception:
            pass
        return "\n".join(lines)

    def _run_doctor(self) -> str:
        from bagel.cli.display.doctor import run_diagnostics
        run_diagnostics()
        return ""

    def _display_active_config(self) -> str:
        import yaml
        merged = self.cfg_sub.load_merged_dict()
        return yaml.safe_dump(merged, sort_keys=True)

    def _display_workflow_policy(self, view: str = "") -> str:
        target = (view or "experience").strip().lower()
        if target in {"experience", "contract"}:
            self._workflow_experience = workflow_experience_contract(self.workflow_policy)
            return self._workflow_experience
        if target in {"context", "prompt"}:
            self._workflow_context = workflow_context_for_prompt(self.workflow_policy)
            return self._workflow_context
        if target == "yaml":
            return workflow_policy_to_yaml(self.workflow_policy)
        return "Usage: /workflow [experience|context|yaml]"

    def _display_experience_contract(self, view: str = "") -> str:
        target = (view or "experience").strip().lower()
        if target in {"experience", "contract", "summary"}:
            self._workflow_experience = workflow_experience_contract(self.workflow_policy)
            return self._workflow_experience
        if target in {"context", "prompt"}:
            self._workflow_context = workflow_context_for_prompt(self.workflow_policy)
            return self._workflow_context
        if target == "yaml":
            return workflow_policy_to_yaml(self.workflow_policy)
        return "Usage: /experience [summary|context|yaml]"

    def _ask_sidebar(self, question: str) -> str:
        if not question:
            return "Usage: /btw <your question>"
        
        self.console.print(f"\n[bold yellow]btw:[/bold yellow] [dim]{question}[/dim]")
        executor_config = self.cfg.models.get("executor")
        if executor_config and executor_config.enabled:
            from bagel.models.gateway import ChatMessage
            try:
                _, res = self.runtime.model_gateway.complete_structured(
                    "executor",
                    executor_config,
                    [
                        ChatMessage(role="system", content="You are a helpful coding assistant. Give a very short answer (max 3 sentences)."),
                        ChatMessage(role="user", content=question),
                    ],
                    str
                )
                return f"\n[bold green]Answer:[/bold green] {res.raw_text}"
            except Exception as e:
                return f"Model completion failed: {e}"
        
        return "\n[bold green]Answer:[/bold green] Deterministic mock reply: Make sure your target coordinates match AST nodes."

    # ------------------------------------------------------------------
    # Genesis Mission Handlers (Task 26)
    # ------------------------------------------------------------------

    def _genesis_status(self) -> str:
        """Handle /genesis command — show current mission and phase status."""
        if not self._genesis_mpd:
            return "No active Genesis mission. Start one with: bagel genesis --mission genesis --vision <file>"

        lines = ["[bold orange3]BAGEL Genesis — Mission Status[/bold orange3]", ""]
        for line in self._genesis_mpd.strip().split("\n"):
            if line.startswith("#"):
                lines.append(f"[bold yellow]{line}[/bold yellow]")
            elif "Phase Status" in line or "Mission Type" in line:
                lines.append(f"[cyan]{line}[/cyan]")
            elif "Current Phase" in line:
                lines.append(f"[bold green]{line}[/bold green]")
            elif "Blocking Issues" in line:
                lines.append(f"[bold red]{line}[/bold red]")
            elif "Cost So Far" in line:
                lines.append(f"[yellow]{line}[/yellow]")
            else:
                lines.append(line)
        return "\n".join(lines)

    def _genesis_progress(self) -> str:
        """Handle /progress command — show detailed phase progress."""
        from bagel.genesis.mpd import MasterProgressDocument
        from bagel.genesis.mission import GenesisMission

        progress_path = Path.cwd() / ".bagel" / "progress.md"
        if not progress_path.exists():
            return "No .bagel/progress.md found. No active Genesis mission."

        try:
            mpd = MasterProgressDocument()
            mpd.load(progress_path)
        except Exception:
            return f"Failed to load progress.md"

        lines = ["[bold orange3]Genesis Mission — Detailed Progress[/bold orange3]", ""]

        # Show phase status table
        table = Table(box=ROUNDED)
        table.add_column("Phase", style="cyan")
        table.add_column("Status", style="yellow")
        table.add_column("Duration", style="magenta")

        mission = GenesisMission()
        # Build a lookup from completed/skipped/failed phases
        phase_map: dict[str, tuple[str, float]] = {}
        for p in mpd.completed_phases:
            phase_map[p.id] = ("completed", p.duration_seconds)
        for p in mpd.skipped_phases:
            phase_map[p.id] = ("skipped", p.duration_seconds)
        for p in mpd.failed_phases:
            phase_map[p.id] = ("failed", p.duration_seconds)
        if mpd.current_phase:
            phase_map[mpd.current_phase.id] = (mpd.current_phase.status.value, mpd.current_phase.duration_seconds)

        for phase in mission.get_phases():
            status, duration_data = phase_map.get(phase.id, ("pending", 0))
            if duration_data:
                duration_str = f"{duration_data:.1f}s"
            else:
                duration_str = "-"

            if status == "completed":
                status_display = "[green]✓[/green]"
            elif status == "running":
                status_display = "[bold yellow]▶[/bold yellow]"
            elif status == "failed":
                status_display = "[red]✗[/red]"
            elif status == "skipped":
                status_display = "[dim]-[/dim]"
            else:
                status_display = "[dim]○[/dim]"

            table.add_row(phase.id, status_display, duration_str)

        self.console.print(table)

        # Show blocking issues
        if mpd.blocking_issues:
            lines.append("")
            lines.append("[bold red]Blocking Issues:[/bold red]")
            for issue in mpd.blocking_issues:
                lines.append(f"  • {issue}")

        # Show cost
        if mpd.cost.by_role:
            lines.append("")
            lines.append("[yellow]Cost Breakdown:[/yellow]")
            for role, amount in mpd.cost.by_role.items():
                lines.append(f"  {role}: ${amount:.4f}")

        return "\n".join(lines)

    def _genesis_review(self) -> str:
        """Handle /review command — show latest async review reports."""
        review_dir = Path.cwd() / ".bagel" / "reviews"
        if not review_dir.exists():
            return "No Genesis review reports found. Background reviews may not have completed yet."

        reports = sorted(review_dir.glob("*.md"))
        if not reports:
            return "No review reports found in .bagel/reviews/."

        lines = ["[bold orange3]Genesis Background Review Reports[/bold orange3]", ""]
        for report in reports:
            try:
                content = report.read_text(encoding="utf-8")
                first_lines = content.strip().split("\n")[:15]
                lines.append(f"[cyan]--- {report.name} ---[/cyan]")
                lines.extend(first_lines)
                lines.append("")
            except Exception as e:
                lines.append(f"[red]Error reading {report.name}: {e}[/red]")

        return "\n".join(lines)

    @property
    def IsSessionBusy(self) -> bool:
        return self._is_session_busy

    def _start_inactivity_timer(self) -> None:
        import threading
        def timer_loop():
            while True:
                time.sleep(1.0)
                if self._is_session_busy:
                    continue
                if time.time() - self._last_activity >= 30.0:
                    if not self._audit_triggered:
                        self._audit_triggered = True
                        self._trigger_background_audit()
        threading.Thread(target=timer_loop, daemon=True).start()

    def _trigger_background_audit(self) -> None:
        fig = getattr(self.runtime, "latest_fig", None)
        workspace = getattr(self.runtime, "latest_workspace", None)
        if not fig or not workspace:
            return
            
        import threading
        def run():
            try:
                from bagel.graph.snapshots import freeze_graph
                snapshot = freeze_graph(fig, workspace.run_dir / "graph_snapshots")
                self.console.print("\n[dim][Background Audit] 30s idle detected: running background committee audit...[/dim]")
                
                fb = None
                for _, data in fig.graph.nodes(data=True):
                    if data.get("node_type") == "feedback":
                        fb = data["payload"]
                        break
                
                if fb:
                    from bagel.schemas.feedback import FeedbackNode
                    from pydantic import TypeAdapter
                    fb_node = TypeAdapter(FeedbackNode).validate_python(fb)
                    
                    shadow = self.runtime.projector.project(
                        snapshot,
                        omitted_belief_anchors=[],
                        patch_diff_fingerprints=[],
                        ast_summary={},
                        dataflow_summary={},
                        workspace=workspace.root,
                        target_files=[],
                    )
                    
                    self.runtime.committee.run_audit(
                        shadow_graph=shadow,
                        feedback=fb_node,
                        graph=fig,
                        entropy=0.0,
                        feedback_id=fb_node.feedback_id,
                        hub_belief_challenged=False,
                        is_final_delivery=False,
                        single_auditor_conflict=0.0
                    )
                    self.console.print("[dim][Background Audit] Background committee audit completed successfully. FIG topology verified.[/dim]")
            except Exception as e:
                pass
        threading.Thread(target=run, daemon=True).start()
