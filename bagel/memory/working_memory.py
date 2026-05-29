from __future__ import annotations

from typing import Any


# Characters threshold for switching from verbose to compact format.
# Lowered from 200k to 80k to keep context lean for prompt compilation.
_COMPACT_THRESHOLD_CHARS = 80_000


class WorkingMemory:
    """Tracks active thoughts, tools called, and tool results inside an iteration turn."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []

    def record_step(self, thought: str, tool_name: str, args: dict[str, Any], output: str, success: bool) -> None:
        self.steps.append({
            "thought": thought,
            "tool": tool_name,
            "args": args,
            "output": output,
            "success": success,
        })

    def _verbose_history(self) -> str:
        """Full verbose history — kept for detailed debugging."""
        history_lines = []
        for idx, step in enumerate(self.steps):
            history_lines.append(f"=== Step {idx+1} ===")
            history_lines.append(f"Thought: {step['thought']}")
            history_lines.append(f"Tool Call: {step['tool']}({step['args']})")
            history_lines.append(f"Tool Exit Status: {'Success' if step['success'] else 'Failure'}")
            history_lines.append(f"Tool Output:\n{step['output']}")
            history_lines.append("")
        return "\n".join(history_lines)

    def _compact_history(self) -> str:
        """Compact one-liner format: Step N: tool(args) -> Status [summary]"""
        history_lines = []
        for idx, step in enumerate(self.steps):
            args_str = ", ".join(f"{k}={v}" for k, v in step["args"].items())
            status = "Success" if step["success"] else "Failure"
            output = step["output"]
            # Summarize output: first line or truncated
            output_summary = output.split("\n")[0] if output else ""
            if len(output_summary) > 80:
                output_summary = output_summary[:77] + "..."
            # Count lines in output for a size hint
            line_count = output.count("\n") + 1 if output else 0
            summary = f"[{line_count} lines]" if line_count > 1 else ""
            history_lines.append(
                f"Step {idx+1}: {step['tool']}({args_str}) -> {status} {summary}"
            )
        return "\n".join(history_lines)

    def format_history_for_model(self, *, compact: bool | None = None) -> str:
        """Format tool execution history for model consumption.

        Parameters
        ----------
        compact : bool or None
            Force compact (True) or verbose (False) format.
            If None (default), auto-selects based on character threshold.
        """
        if not self.steps:
            return "No tool execution history in this turn yet."

        verbose = self._verbose_history()

        if compact is None:
            # Auto-select: use compact if verbose exceeds threshold
            compact = len(verbose) > _COMPACT_THRESHOLD_CHARS

        if compact:
            return self._compact_history()
        return verbose
