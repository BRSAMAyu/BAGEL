from __future__ import annotations

from typing import Any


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

    def format_history_for_model(self) -> str:
        if not self.steps:
            return "No tool execution history in this turn yet."

        history_lines = []
        for idx, step in enumerate(self.steps):
            history_lines.append(f"=== Step {idx+1} ===")
            history_lines.append(f"Thought: {step['thought']}")
            history_lines.append(f"Tool Call: {step['tool']}({step['args']})")
            history_lines.append(f"Tool Exit Status: {'Success' if step['success'] else 'Failure'}")
            history_lines.append(f"Tool Output:\n{step['output']}")
            history_lines.append("")

        return "\n".join(history_lines)
