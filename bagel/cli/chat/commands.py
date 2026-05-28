from __future__ import annotations

from typing import Any, Callable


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
        lines = ["Available Slash Commands:"]
        for name, info in sorted(self.commands.items()):
            lines.append(f"  {name:<12} - {info['description']}")
        return "\n".join(lines)


def setup_default_commands(registry: SlashCommandRegistry) -> None:
    # Registrations will link to display functions
    registry.register("/help", "List all available commands", lambda _: registry.get_help_text())
    registry.register("/clear", "Clear chat screen history", lambda _: "\n" * 50 + "=== Screen Cleared ===")
    registry.register("/cost", "Show current run token and dollar cost metrics", lambda _: "Current ledger cost statistics compiled.")
