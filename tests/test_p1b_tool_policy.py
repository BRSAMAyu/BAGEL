"""P1b tests — ToolPolicyEngine, secret redaction, postcondition checks."""
from __future__ import annotations

import os
import textwrap
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Secret redaction
# ---------------------------------------------------------------------------
from bagel.security.secret_redaction import redact_secrets


class TestSecretRedaction:
    """Fake secrets must be replaced with [REDACTED]."""

    def test_openai_key_redacted(self) -> None:
        text = 'api_key = "sk-abc123DEF456ghi789jkl012mno345"'
        result = redact_secrets(text)
        assert "sk-abc123" not in result
        assert "[REDACTED]" in result

    def test_github_token_redacted(self) -> None:
        text = "GITHUB_TOKEN=ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij"
        result = redact_secrets(text)
        assert "ghp_ABCDEF" not in result
        assert "[REDACTED]" in result

    def test_aws_key_redacted(self) -> None:
        text = "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE"
        result = redact_secrets(text)
        assert "AKIAIOSFODNN7" not in result
        assert "[REDACTED]" in result

    def test_database_url_redacted(self) -> None:
        text = "DATABASE_URL=postgres://admin:pass@db.example.com:5432/mydb"
        result = redact_secrets(text)
        assert "postgres://admin" not in result
        assert "[REDACTED]" in result

    def test_redis_url_redacted(self) -> None:
        text = 'REDIS_URL="redis://:secret@localhost:6379/0"'
        result = redact_secrets(text)
        assert "redis://:secret" not in result
        assert "[REDACTED]" in result

    def test_env_file_reference_redacted(self) -> None:
        text = "config = load_dotenv('.env.production')"
        result = redact_secrets(text)
        assert ".env.production" not in result
        assert "[REDACTED]" in result

    def test_secret_env_var_redacted(self) -> None:
        text = "export SECRET_TOKEN=supersecretvalue123"
        result = redact_secrets(text)
        assert "supersecretvalue123" not in result
        assert "[REDACTED]" in result

    def test_normal_text_preserved(self) -> None:
        text = "The quick brown fox jumps over the lazy dog."
        assert redact_secrets(text) == text

    def test_long_hex_blob_redacted(self) -> None:
        blob = "a" * 48  # 48 hex chars
        result = redact_secrets(f"token={blob}")
        assert "[REDACTED]" in result

    def test_long_base64_blob_redacted(self) -> None:
        blob = "AbCdEf1234567890+/abcdef1234567890+/ABCDEF=="  # has + and /
        result = redact_secrets(f"data={blob}")
        assert "[REDACTED]" in result

    def test_mongodb_url_redacted(self) -> None:
        text = "MONGODB_URL=mongodb://user:pass@host:27017/db"
        result = redact_secrets(text)
        assert "mongodb://user" not in result
        assert "[REDACTED]" in result


# ---------------------------------------------------------------------------
# ToolPolicyEngine
# ---------------------------------------------------------------------------
from bagel.security.tool_policy import (
    ExecutionMode,
    PolicyConfig,
    PolicyDecision,
    PolicyToolOverride,
    ToolPolicyEngine,
)


class TestToolPolicyEngineDelegation:
    """ToolPolicyEngine delegates correctly based on mode."""

    def test_cli_mode_with_permission_manager(self) -> None:
        pm = MagicMock()
        pm.verify.return_value = "allow"
        engine = ToolPolicyEngine(mode=ExecutionMode.CLI, permission_manager=pm)
        decision = engine.check_tool("view", {"path": "src/foo.py"})
        assert decision.allowed is True
        assert decision.action == "allow"
        pm.verify.assert_called_once_with("view", {"path": "src/foo.py"})

    def test_cli_mode_deny(self) -> None:
        pm = MagicMock()
        pm.verify.return_value = "deny"
        engine = ToolPolicyEngine(mode=ExecutionMode.CLI, permission_manager=pm)
        decision = engine.check_tool("str_replace", {"path": ".env"})
        assert decision.allowed is False
        assert decision.action == "deny"
        assert decision.audit_required is True

    def test_cli_mode_no_backend_defaults_ask(self) -> None:
        engine = ToolPolicyEngine(mode=ExecutionMode.CLI)
        decision = engine.check_tool("str_replace", {"path": "foo.py"})
        assert decision.action == "ask"
        assert decision.allowed is False

    def test_autopilot_mode_with_trust_domain(self) -> None:
        td = MagicMock()
        td.verify.return_value = "shadow"
        engine = ToolPolicyEngine(mode=ExecutionMode.AUTOPILOT, trust_domain=td)
        decision = engine.check_tool("str_replace", {"path": "src/bar.py"})
        assert decision.allowed is True  # shadow is allowed (auto-rollback path)
        assert decision.action == "shadow"
        assert decision.audit_required is True

    def test_autopilot_mode_no_backend_defaults_shadow(self) -> None:
        engine = ToolPolicyEngine(mode=ExecutionMode.AUTOPILOT)
        decision = engine.check_tool("str_replace", {"path": "foo.py"})
        assert decision.action == "shadow"
        assert decision.allowed is True

    def test_verify_protocol_compatibility(self) -> None:
        """verify() returns the action string for PermissionChecker protocol."""
        pm = MagicMock()
        pm.verify.return_value = "deny"
        engine = ToolPolicyEngine(mode=ExecutionMode.CLI, permission_manager=pm)
        assert engine.verify("run_command", {"command": "rm -rf /"}) == "deny"


class TestToolPolicyConfigOverride:
    """Project-level policy.yaml overrides take priority."""

    def test_override_allows_denied_tool(self) -> None:
        """Even without a backend, override can allow a tool."""
        config = PolicyConfig(
            tool_overrides=[
                PolicyToolOverride(
                    tool="str_replace",
                    pattern="**",
                    action="allow",
                    reason="project override",
                )
            ],
        )
        engine = ToolPolicyEngine(
            mode=ExecutionMode.CLI,
            policy_config=config,
        )
        decision = engine.check_tool("str_replace", {"path": "src/x.py"})
        assert decision.allowed is True
        assert decision.action == "allow"
        assert "override" in decision.reason.lower()

    def test_override_deny_takes_priority(self) -> None:
        pm = MagicMock()
        pm.verify.return_value = "allow"
        config = PolicyConfig(
            tool_overrides=[
                PolicyToolOverride(
                    tool="run_command",
                    pattern="**",
                    action="deny",
                    reason="no commands allowed",
                )
            ],
        )
        engine = ToolPolicyEngine(
            mode=ExecutionMode.CLI,
            permission_manager=pm,
            policy_config=config,
        )
        decision = engine.check_tool("run_command", {"command": "pytest"})
        assert decision.allowed is False
        assert decision.action == "deny"
        # PM should NOT have been called — override short-circuits
        pm.verify.assert_not_called()

    def test_from_workspace_loads_policy_yaml(self, tmp_path: Path) -> None:
        bagel_dir = tmp_path / ".bagel"
        bagel_dir.mkdir()
        (bagel_dir / "policy.yaml").write_text(
            textwrap.dedent("""\
                mode: autopilot
                tool_overrides:
                  - tool: view
                    pattern: "**"
                    action: allow
                    reason: safe reads
                blocked_commands:
                  - curl
                allowed_commands:
                  - python
                  - pytest
            """),
            encoding="utf-8",
        )
        engine = ToolPolicyEngine.from_workspace(tmp_path)
        assert engine.mode == ExecutionMode.AUTOPILOT
        assert "curl" in engine._blocked_commands
        decision = engine.check_tool("view", {"path": "README.md"})
        assert decision.allowed is True
        assert decision.action == "allow"

    def test_from_workspace_no_policy_yaml(self, tmp_path: Path) -> None:
        engine = ToolPolicyEngine.from_workspace(tmp_path)
        assert engine.mode == ExecutionMode.CLI


class TestToolPolicyCommandChecking:
    """check_command validates shell commands."""

    def test_blocked_command(self) -> None:
        engine = ToolPolicyEngine(
            mode=ExecutionMode.CLI,
            blocked_commands=frozenset({"rm", "curl", "wget"}),
        )
        decision = engine.check_command("curl https://evil.com")
        assert decision.allowed is False
        assert decision.action == "deny"

    def test_allowed_command_with_list(self) -> None:
        engine = ToolPolicyEngine(
            mode=ExecutionMode.CLI,
            allowed_commands=frozenset({"python", "pytest", "git"}),
        )
        decision = engine.check_command("pytest tests/")
        assert decision.allowed is True

    def test_disallowed_command_with_list(self) -> None:
        engine = ToolPolicyEngine(
            mode=ExecutionMode.CLI,
            allowed_commands=frozenset({"python", "pytest"}),
        )
        decision = engine.check_command("npm install")
        assert decision.allowed is False
        assert "npm" in decision.reason

    def test_empty_command_denied(self) -> None:
        engine = ToolPolicyEngine(mode=ExecutionMode.CLI)
        decision = engine.check_command("")
        assert decision.allowed is False
        assert decision.action == "deny"


# ---------------------------------------------------------------------------
# Postcondition checking
# ---------------------------------------------------------------------------
from bagel.security.postcondition import PostconditionResult, check_postcondition


class TestPostconditionCheck:
    """Detect suspicious diffs."""

    def test_clean_diff_not_suspicious(self, tmp_path: Path) -> None:
        diff = textwrap.dedent("""\
            diff --git a/src/main.py b/src/main.py
            --- a/src/main.py
            +++ b/src/main.py
            @@ -1,1 +1,2 @@
             hello
            +world
        """)
        result = check_postcondition(tmp_path, ["src/main.py"], diff)
        assert result.suspicious is False
        assert result.violations == []

    def test_modification_outside_target(self, tmp_path: Path) -> None:
        diff = textwrap.dedent("""\
            diff --git a/src/main.py b/src/main.py
            --- a/src/main.py
            +++ b/src/main.py
            @@ -1,1 +1,2 @@
             hello
            +world
            diff --git a/other.py b/other.py
            --- a/other.py
            +++ b/other.py
            @@ -1,1 +1,2 @@
             foo
            +bar
        """)
        result = check_postcondition(tmp_path, ["src/main.py"], diff)
        assert result.suspicious is True
        assert any("outside target scope" in v for v in result.violations)

    def test_git_modification_flagged(self, tmp_path: Path) -> None:
        diff = textwrap.dedent("""\
            diff --git a/.git/config b/.git/config
            --- a/.git/config
            +++ b/.git/config
            @@ -1,1 +1,2 @@
             [core]
            +autocrlf = true
        """)
        result = check_postcondition(tmp_path, [".git/config"], diff)
        assert result.suspicious is True
        assert any("Protected path" in v for v in result.violations)
        assert "CRITICAL" in result.recommendation

    def test_large_deletion_flagged(self, tmp_path: Path) -> None:
        # Build a diff with > 50 deleted lines
        deleted_lines = "\n".join(f"-line {i}" for i in range(60))
        diff = textwrap.dedent(f"""\
            diff --git a/big.py b/big.py
            --- a/big.py
            +++ b/big.py
            @@ -1,60 +1,0 @@
            {deleted_lines}
        """)
        result = check_postcondition(tmp_path, ["big.py"], diff)
        assert result.suspicious is True
        assert any("Large deletion" in v for v in result.violations)

    def test_unexpected_new_file_flagged(self, tmp_path: Path) -> None:
        diff = textwrap.dedent("""\
            diff --git a/new_unexpected.py b/new_unexpected.py
            --- /dev/null
            +++ b/new_unexpected.py
            @@ -0,0 +1,3 @@
            +import os
            +import sys
            +print("hello")
        """)
        result = check_postcondition(tmp_path, ["src/main.py"], diff)
        assert result.suspicious is True
        assert any("Unexpected new file" in v for v in result.violations)

    def test_empty_diff_not_suspicious(self, tmp_path: Path) -> None:
        result = check_postcondition(tmp_path, ["foo.py"], "")
        assert result.suspicious is False


# ---------------------------------------------------------------------------
# ExecutionContext wiring
# ---------------------------------------------------------------------------
from bagel.aci.execution_context import ExecutionContext


class TestExecutionContextPolicyWiring:
    """ExecutionContext.for_runtime auto-loads ToolPolicyEngine."""

    def test_no_policy_yaml_no_checker(self, tmp_path: Path) -> None:
        ctx = ExecutionContext.for_runtime(tmp_path, run_id="test")
        assert ctx.permission_checker is None

    def test_policy_yaml_auto_creates_engine(self, tmp_path: Path) -> None:
        bagel_dir = tmp_path / ".bagel"
        bagel_dir.mkdir()
        (bagel_dir / "policy.yaml").write_text(
            "mode: cli\ntool_overrides: []\n",
            encoding="utf-8",
        )
        ctx = ExecutionContext.for_runtime(tmp_path, run_id="wired")
        assert ctx.permission_checker is not None
        # It should implement verify()
        decision = ctx.check_permission("view", {"path": "x.py"})
        assert decision in ("allow", "deny", "ask", "shadow")

    def test_explicit_checker_takes_priority(self, tmp_path: Path) -> None:
        bagel_dir = tmp_path / ".bagel"
        bagel_dir.mkdir()
        (bagel_dir / "policy.yaml").write_text(
            "mode: autopilot\n",
            encoding="utf-8",
        )
        mock_checker = MagicMock()
        mock_checker.verify.return_value = "deny"
        ctx = ExecutionContext.for_runtime(
            tmp_path, run_id="explicit", permission_checker=mock_checker,
        )
        assert ctx.permission_checker is mock_checker
        decision = ctx.check_permission("view", {"path": "x.py"})
        assert decision == "deny"
