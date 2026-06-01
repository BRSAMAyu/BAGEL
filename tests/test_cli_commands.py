from __future__ import annotations

from bagel.cli.chat.commands import SlashCommandRegistry, setup_default_commands


class _FakeApp:
    def _display_workflow_policy(self, arg: str = "") -> str:
        return f"workflow:{arg or 'experience'}"

    def _display_experience_contract(self, arg: str = "") -> str:
        return f"experience:{arg or 'summary'}"


def test_slash_command_registry():
    registry = SlashCommandRegistry()
    setup_default_commands(registry, _FakeApp())
    
    # Verify help contains default commands
    help_text = registry.dispatch("/help")
    assert "/help" in help_text
    assert "/clear" in help_text
    assert "/cost" in help_text
    assert "/experience" in help_text

    # Test custom command registration and dispatch
    registry.register("/echo", "Echo back argument", lambda arg: f"Echo: {arg}")
    res = registry.dispatch("/echo hello world")
    assert res == "Echo: hello world"

    # Test workflow/experience argument routing
    assert registry.dispatch("/workflow yaml") == "workflow:yaml"
    assert registry.dispatch("/experience context") == "experience:context"

    # Test invalid command
    err = registry.dispatch("/invalid")
    assert "Error: Command" in err
