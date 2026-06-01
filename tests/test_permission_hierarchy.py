"""Tests for the production permission hierarchy.

Validates the decision chain:
  1. Explicit deny — protected paths, credentials
  2. Tool-specific check_permissions
  3. Mode default — plan/build/auto/bypass rules
  4. Approval cache — previously approved operations
"""
from __future__ import annotations

import pytest
from pathlib import Path
from unittest.mock import MagicMock

from bagel.aci.execution_context import ExecutionContext, ApprovalCache, ToolRegistry
from bagel.aci.tool_base import Tool, ToolResult
from bagel.cli.chat.permissions import PermissionManager, PermissionMode


# ---------------------------------------------------------------------------
# Test tools
# ---------------------------------------------------------------------------

class ReadOnlyTool(Tool):
    name = "view"
    description = "Read a file"
    @property
    def is_read_only(self) -> bool:
        return True
    def run(self, workspace: Path, args: dict) -> ToolResult:
        return ToolResult(True, "content")

class WriteTool(Tool):
    name = "str_replace"
    description = "Edit a file"
    @property
    def is_read_only(self) -> bool:
        return False
    @property
    def is_concurrency_safe(self) -> bool:
        return False
    def run(self, workspace: Path, args: dict) -> ToolResult:
        return ToolResult(True, "edited")

class CommandTool(Tool):
    name = "run_command"
    description = "Execute a command"
    @property
    def is_read_only(self) -> bool:
        return False
    @property
    def permission_scope(self) -> str:
        return "dangerous"
    def run(self, workspace: Path, args: dict) -> ToolResult:
        return ToolResult(True, "output")


# ---------------------------------------------------------------------------
# Protected path tests
# ---------------------------------------------------------------------------

class TestProtectedPaths:
    """Protected paths must be enforced regardless of mode (even BYPASS)."""

    def _make_ctx(self, mode: PermissionMode = PermissionMode.BYPASS) -> ExecutionContext:
        pm = PermissionManager(mode=mode)
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=pm,
        )
        # Register tools so is_read_only checks work
        ctx.tool_registry.register(WriteTool())
        ctx.tool_registry.register(CommandTool())
        ctx.tool_registry.register(ReadOnlyTool())
        return ctx

    def test_deny_write_to_git(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": ".git/config", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_write_to_bagit(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": ".bagel/state.json", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_write_to_env_file(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": ".env", "old_str": "KEY=old", "new_str": "KEY=new"})
        assert result == "deny"

    def test_deny_write_to_credentials(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "credentials.json", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_write_to_pem(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "server.pem", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_write_to_secrets(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "secrets.yaml", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_write_to_ssh(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("insert", {"path": ".ssh/id_rsa", "after_line": 0, "new_str": "key data"})
        assert result == "deny"

    def test_deny_command_with_git_path(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "echo hack >> .git/config"})
        assert result == "deny"

    def test_deny_command_exposing_env(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "cat .env"})
        assert result == "deny"

    def test_deny_command_printenv(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "printenv"})
        assert result == "deny"

    def test_allow_normal_file_edit(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        # In BYPASS mode, normal files should be allowed
        assert result == "allow"

    def test_allow_read_of_protected_path(self):
        """Read tools should still be able to read protected paths."""
        ctx = self._make_ctx()
        result = ctx.check_permission("view", {"path": ".env"})
        assert result == "allow"

    def test_protected_paths_enforced_in_all_modes(self):
        """Even in BYPASS mode, protected paths must be denied."""
        for mode in PermissionMode:
            ctx = self._make_ctx(mode=mode)
            result = ctx.check_permission("str_replace", {"path": ".git/config", "old_str": "x", "new_str": "y"})
            assert result == "deny", f"Protected path should be denied in {mode.value} mode"


# ---------------------------------------------------------------------------
# Plan mode tests
# ---------------------------------------------------------------------------

class TestPlanMode:
    """Plan mode should only allow read-only tools."""

    def _make_ctx(self) -> ExecutionContext:
        pm = PermissionManager(mode=PermissionMode.PLAN)
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=pm,
        )
        ctx.tool_registry.register(ReadOnlyTool())
        ctx.tool_registry.register(WriteTool())
        ctx.tool_registry.register(CommandTool())
        return ctx

    def test_allow_read_only_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("view", {"path": "src/main.py"})
        assert result == "allow"

    def test_deny_write_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        assert result == "deny"

    def test_deny_command_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "python3 test.py"})
        assert result == "deny"

    def test_deny_insert_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("insert", {"path": "src/main.py", "after_line": 5, "new_str": "code"})
        assert result == "deny"

    def test_allow_search_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("view", {"path": "src/"})
        assert result == "allow"


# ---------------------------------------------------------------------------
# Build mode tests
# ---------------------------------------------------------------------------

class TestBuildMode:
    """Build mode: read=allow, write=ask, dangerous=deny/ask."""

    def _make_ctx(self) -> ExecutionContext:
        pm = PermissionManager(mode=PermissionMode.BUILD)
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=pm,
        )
        ctx.tool_registry.register(ReadOnlyTool())
        ctx.tool_registry.register(WriteTool())
        ctx.tool_registry.register(CommandTool())
        return ctx

    def test_allow_read_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("view", {"path": "src/main.py"})
        assert result == "allow"

    def test_ask_for_write_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        assert result == "ask"

    def test_ask_for_command_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "python3 test.py"})
        assert result == "ask"


# ---------------------------------------------------------------------------
# Auto mode tests
# ---------------------------------------------------------------------------

class TestAutoMode:
    """Auto mode: most operations allowed, protected paths still enforced."""

    def _make_ctx(self) -> ExecutionContext:
        pm = PermissionManager(mode=PermissionMode.AUTO)
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=pm,
        )
        ctx.tool_registry.register(ReadOnlyTool())
        ctx.tool_registry.register(WriteTool())
        ctx.tool_registry.register(CommandTool())
        return ctx

    def test_allow_write_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        assert result == "allow"

    def test_allow_command_tools(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("run_command", {"command": "python3 test.py"})
        assert result == "allow"

    def test_still_deny_protected_paths(self):
        ctx = self._make_ctx()
        result = ctx.check_permission("str_replace", {"path": ".env", "old_str": "x", "new_str": "y"})
        assert result == "deny"


# ---------------------------------------------------------------------------
# Approval cache tests
# ---------------------------------------------------------------------------

class TestApprovalCache:
    """Approval cache allows previously approved operations to auto-allow."""

    def test_approved_operation_auto_allows(self):
        cache = ApprovalCache()
        cache.record("str_replace", {"path": "src/main.py"})

        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.BUILD),
            approval_cache=cache,
        )
        ctx.tool_registry.register(WriteTool())

        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        assert result == "allow"

    def test_unapproved_operation_still_asks(self):
        cache = ApprovalCache()
        # Record approval for a DIFFERENT file
        cache.record("str_replace", {"path": "src/other.py"})

        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.BUILD),
            approval_cache=cache,
        )
        ctx.tool_registry.register(WriteTool())

        result = ctx.check_permission("str_replace", {"path": "src/main.py", "old_str": "x", "new_str": "y"})
        assert result == "ask"

    def test_cache_clear_resets(self):
        cache = ApprovalCache()
        cache.record("str_replace", {"path": "src/main.py"})
        cache.clear()
        assert not cache.check("str_replace", {"path": "src/main.py"})

    def test_protected_path_not_overridable_by_cache(self):
        """Even with cache hit, protected paths must still be denied."""
        cache = ApprovalCache()
        cache.record("str_replace", {"path": ".env"})

        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.BYPASS),
            approval_cache=cache,
        )
        ctx.tool_registry.register(WriteTool())

        result = ctx.check_permission("str_replace", {"path": ".env", "old_str": "x", "new_str": "y"})
        assert result == "deny"


# ---------------------------------------------------------------------------
# Tool registry tests
# ---------------------------------------------------------------------------

class TestToolRegistry:
    def test_register_and_check_read_only(self):
        registry = ToolRegistry()
        registry.register(ReadOnlyTool())
        assert registry.is_read_only("view") is True

    def test_write_tool_not_read_only(self):
        registry = ToolRegistry()
        registry.register(WriteTool())
        assert registry.is_read_only("str_replace") is False

    def test_unknown_tool_treated_as_write_capable(self):
        registry = ToolRegistry()
        assert registry.is_read_only("unknown_tool") is False

    def test_check_permissions_delegates_to_tool(self):
        registry = ToolRegistry()
        tool = WriteTool()
        tool.check_permissions = lambda args, ws: "Custom denial reason"
        registry.register(tool)

        result = registry.check_permissions("str_replace", {}, Path("/workspace"))
        assert result == "Custom denial reason"

    def test_check_permissions_none_when_no_check(self):
        registry = ToolRegistry()
        registry.register(WriteTool())
        result = registry.check_permissions("str_replace", {}, Path("/workspace"))
        assert result is None


# ---------------------------------------------------------------------------
# Audit log tests
# ---------------------------------------------------------------------------

class TestAuditLog:
    def test_denied_operations_recorded(self):
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.PLAN),
        )
        ctx.tool_registry.register(WriteTool())

        ctx.check_permission("str_replace", {"path": "src/main.py"})
        denied = ctx.denied_log()
        assert len(denied) == 1
        assert denied[0]["tool"] == "str_replace"
        assert denied[0]["decision"] == "deny"

    def test_all_decisions_logged(self):
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.AUTO),
        )
        ctx.tool_registry.register(ReadOnlyTool())
        ctx.tool_registry.register(WriteTool())

        ctx.check_permission("view", {"path": "test.py"})
        ctx.check_permission("str_replace", {"path": "test.py"})
        assert len(ctx.audit_log) == 2

    def test_protected_path_denial_includes_reason(self):
        ctx = ExecutionContext(
            workspace_root=Path("/workspace"),
            permission_checker=PermissionManager(mode=PermissionMode.BYPASS),
        )
        ctx.tool_registry.register(WriteTool())

        ctx.check_permission("str_replace", {"path": ".git/config"})
        denied = ctx.denied_log()
        assert len(denied) == 1
        assert "Protected path" in denied[0]["reason"]


# ---------------------------------------------------------------------------
# PermissionManager mode tests
# ---------------------------------------------------------------------------

class TestPermissionManagerModes:
    def test_plan_mode_denies_writes(self):
        pm = PermissionManager(mode=PermissionMode.PLAN)
        assert pm.verify("str_replace", {"path": "test.py"}) == "deny"
        assert pm.verify("insert", {"path": "test.py"}) == "deny"
        assert pm.verify("run_command", {"command": "ls"}) == "deny"

    def test_plan_mode_allows_reads(self):
        pm = PermissionManager(mode=PermissionMode.PLAN)
        assert pm.verify("view", {"path": "test.py"}) == "allow"
        assert pm.verify("search_dir", {"pattern": "test"}) == "allow"

    def test_build_mode_asks_for_writes(self):
        pm = PermissionManager(mode=PermissionMode.BUILD)
        assert pm.verify("str_replace", {"path": "test.py"}) == "ask"
        assert pm.verify("run_command", {"command": "ls"}) == "ask"

    def test_build_mode_allows_reads(self):
        pm = PermissionManager(mode=PermissionMode.BUILD)
        assert pm.verify("view", {"path": "test.py"}) == "allow"

    def test_auto_mode_allows(self):
        pm = PermissionManager(mode=PermissionMode.AUTO)
        assert pm.verify("str_replace", {"path": "test.py"}) == "allow"
        assert pm.verify("run_command", {"command": "ls"}) == "allow"

    def test_bypass_mode_allows(self):
        pm = PermissionManager(mode=PermissionMode.BYPASS)
        assert pm.verify("str_replace", {"path": "test.py"}) == "allow"

    def test_custom_rules_override(self):
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("rules:\n  - tool: str_replace\n    pattern: '**'\n    action: allow\n")
            f.flush()
            pm = PermissionManager(mode=PermissionMode.BUILD, rules_path=Path(f.name))
            assert pm.verify("str_replace", {"path": "test.py"}) == "allow"
