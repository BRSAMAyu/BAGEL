from __future__ import annotations

from bagel.cli.chat.commands import SlashCommandRegistry, setup_default_commands


def test_slash_command_registry():
    registry = SlashCommandRegistry()
    setup_default_commands(registry)
    
    # Verify help contains default commands
    help_text = registry.dispatch("/help")
    assert "/help" in help_text
    assert "/clear" in help_text
    assert "/cost" in help_text

    # Test custom command registration and dispatch
    registry.register("/echo", "Echo back argument", lambda arg: f"Echo: {arg}")
    res = registry.dispatch("/echo hello world")
    assert res == "Echo: hello world"

    # Test invalid command
    err = registry.dispatch("/invalid")
    assert "Error: Command" in err
