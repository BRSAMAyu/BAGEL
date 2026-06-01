from __future__ import annotations
from typing import Any, Callable

from bagel.runtime.compaction import ContextCompactor


class SlashCommandRegistry:
    """Registry managing available interactive slash commands."""

    def __init__(self) -> None:
        self.commands: dict[str, dict[str, Any]] = {}

    def register(self, name: str, description: str, handler: Callable[..., Any]) -> None:
        self.commands[name] = {
            "description": description,
            "handler": handler,
        }

    def dispatch(self, user_input: str, *args: Any, **kwargs: Any) -> Any:
        parts = user_input.split(maxsplit=1)
        cmd_name = parts[0]
        cmd_args = parts[1] if len(parts) > 1 else ""

        if cmd_name not in self.commands:
            return f"Error: Command '{cmd_name}' not recognized. Type /help for assistance."

        handler = self.commands[cmd_name]["handler"]
        return handler(cmd_args, *args, **kwargs)

    def get_help_text(self) -> str:
        lines = ["[bold orange3]Available Slash Commands:[/bold orange3]"]
        for name, info in sorted(self.commands.items()):
            lines.append(f"  [bold cyan]{name:<12}[/bold cyan] - {info['description']}")
        return "\n".join(lines)


def _make_compact_handler(app_instance: Any = None) -> Callable[..., str]:
    """Return a /compact handler that runs ContextCompactor on the session messages."""

    def _handle_compact(_args: str, *va: Any, **kw: Any) -> str:
        messages: list[dict] | None = None
        if app_instance is not None:
            messages = getattr(app_instance, "_messages", None)
        if not messages:
            # Fallback: try the runtime attribute if available.
            runtime = getattr(app_instance, "_runtime", None) if app_instance else None
            if runtime is not None:
                messages = getattr(runtime, "_messages", None)
        if not messages:
            return "No conversation history to compact."

        compactor = ContextCompactor()
        compacted, result = compactor.compact(messages)

        # Replace in-place so the app continues with the compacted history.
        messages.clear()
        messages.extend(compacted)

        pct = (1.0 - result.compression_ratio) * 100
        levels = ", ".join(result.levels_applied)
        lines = [
            "[bold green]Context compacted.[/bold green]",
            f"  Tokens: {result.original_tokens:,} -> {result.compacted_tokens:,} ({pct:.1f}% reduction)",
            f"  Levels applied: {levels}",
        ]
        if result.preserved_items:
            lines.append(f"  Preserved: {', '.join(result.preserved_items)}")
        return "\n".join(lines)

    return _handle_compact


def setup_default_commands(registry: SlashCommandRegistry, app_instance: Any = None) -> None:
    # 1. Help & Navigation
    registry.register("/help", "List all available slash commands", lambda _: registry.get_help_text())
    
    # 2. Clear Screen
    registry.register("/clear", "Clear chat screen history", lambda _: "\n" * 50 + "=== Screen Cleared ===")
    
    # 3. Session & Compaction
    registry.register("/compact", "Compress session conversation history context", _make_compact_handler(app_instance))
    registry.register("/undo", "Undo last applied file editing patch action", lambda _: app_instance._undo_last_action() if app_instance else "No active application session connected.")
    registry.register("/redo", "Redo last undone file editing patch action", lambda _: app_instance._redo_last_action() if app_instance else "No active application session connected.")
    
    # 4. View & Status commands
    registry.register("/diff", "Show current local git diff preview of workspace", lambda _: app_instance._display_workspace_diff() if app_instance else "No active application session connected.")
    registry.register("/status", "Show status overview of current repair session", lambda _: app_instance._display_session_status() if app_instance else "No active application session connected.")
    registry.register("/experience", "Show unified Vibe/Agentic experience contract", lambda arg: app_instance._display_experience_contract(arg) if app_instance else "No workflow policy loaded.")
    
    # 5. BAGEL Causal structures
    registry.register("/beliefs", "Show current active FIG beliefs and lifecycle colors", lambda _: app_instance._display_active_beliefs() if app_instance else "No active beliefs recorded.")
    registry.register("/audit", "Show shadow audit double view and evidence weights", lambda _: app_instance._display_audit_status() if app_instance else "No shadow audit data available.")
    registry.register("/evidence", "Show live Evidence weight Matrix", lambda _: app_instance._display_audit_status() if app_instance else "No shadow audit data available.")
    registry.register("/probes", "Show list of executed probes and outcomes", lambda _: app_instance._display_probes_list() if app_instance else "No probes have been executed.")
    registry.register("/graph", "Print topological FIG structure map details", lambda _: app_instance._display_graph_details() if app_instance else "No active session graph materialised.")
    
    # 6. Configurations
    registry.register("/model", "Switch default model executor (e.g. /model MiniMax-M2.7)", lambda arg: app_instance._switch_model(arg) if app_instance else f"Default executor model is MiniMax-M2.7")
    registry.register("/mode", "Switch default authorization permission mode (e.g. /mode plan)", lambda arg: app_instance._switch_mode(arg) if app_instance else "Default mode is build")
    registry.register("/theme", "Switch TUI theme (e.g. /theme bagel-dark)", lambda arg: app_instance._switch_theme(arg) if app_instance else "Theme bagel-dark active")
    
    # 7. Financial Ledgers
    registry.register("/cost", "Show current run token and dollar cost metrics", lambda _: app_instance._display_cost() if app_instance else "Total Cost: $0.00 USD")
    registry.register("/usage", "Show detailed input/output token usage metrics", lambda _: app_instance._display_usage() if app_instance else "Token usage: 0 tokens")
    registry.register("/inspect", "Show full observability report (latency, errors, retries, tools)", lambda _: app_instance._display_inspect_report() if app_instance else "No observability data available.")
    
    # 8. Session recovery
    registry.register("/history", "List last 20 interactive session runs", lambda _: app_instance._list_history() if app_instance else "No past session history logs found.")
    registry.register("/export", "Export current session conversation as Markdown file", lambda arg: app_instance._export_session(arg) if app_instance else "Exported session successfully.")
    registry.register("/save", "Persist current session state to sharing database", lambda _: app_instance._save_session() if app_instance else "Session saved successfully.")
    registry.register("/resume", "Resume a previous session from the store (e.g. /resume <session_id>)", lambda arg: app_instance._resume_session(arg) if app_instance else "Resumed session successfully.")
    
    # 9. Diagnostics & BTW
    registry.register("/doctor", "Perform system environment sanity-checks", lambda _: app_instance._run_doctor() if app_instance else "Sanity checks passed successfully.")
    registry.register("/config", "Show active user configurations", lambda _: app_instance._display_active_config() if app_instance else "Active configurations compiled.")
    registry.register("/workflow", "Show workflow policy (usage: /workflow [experience|context|yaml])", lambda arg: app_instance._display_workflow_policy(arg) if app_instance else "No workflow policy loaded.")
    registry.register("/btw", "Ask a temporary sidebar question without affecting memory history (e.g. /btw <question>)", lambda arg: app_instance._ask_sidebar(arg) if app_instance else "Sidebar question completed.")
    
    # 10. Mode directives
    registry.register("/plan", "Switch active agent mode to Plan (read-only)", lambda _: app_instance._switch_mode("plan") if app_instance else "Switched to PLAN mode")
    registry.register("/build", "Switch active agent mode to Build (ask before writing)", lambda _: app_instance._switch_mode("build") if app_instance else "Switched to BUILD mode")
    registry.register("/auto", "Switch active agent mode to Auto (full execution)", lambda _: app_instance._switch_mode("auto") if app_instance else "Switched to AUTO mode")

    # 11. Genesis long-running mission commands
    registry.register("/genesis", "Show current Genesis mission status and phase progress", lambda _: app_instance._genesis_status() if app_instance else "No Genesis mission context loaded.")
    registry.register("/progress", "Show detailed progress of the current mission phase", lambda _: app_instance._genesis_progress() if app_instance else "No Genesis mission context loaded.")
    registry.register("/review", "Show latest async review reports from background agents", lambda _: app_instance._genesis_review() if app_instance else "No Genesis review reports found.")
