"""Tests for P1a: Permission wiring into execution path."""
from __future__ import annotations

import pytest

from bagel.aci.execution_context import ExecutionContext
from bagel.cli.chat.permissions import PermissionManager, PermissionMode
from bagel.sandbox.command_runner import LocalSandbox


class TestExecutionContext:
    def test_check_permission_auto_mode(self):
        pm = PermissionManager(mode=PermissionMode.AUTO)
        ctx = ExecutionContext(permission_checker=pm)
        assert ctx.check_permission("str_replace", {"path": "foo.py"}) == "allow"

    def test_check_permission_build_mode_read(self):
        pm = PermissionManager(mode=PermissionMode.BUILD)
        ctx = ExecutionContext(permission_checker=pm)
        assert ctx.check_permission("view", {"path": "foo.py"}) == "allow"

    def test_check_permission_build_mode_write(self):
        pm = PermissionManager(mode=PermissionMode.BUILD)
        ctx = ExecutionContext(permission_checker=pm)
        decision = ctx.check_permission("str_replace", {"path": "foo.py"})
        assert decision == "ask"

    def test_check_permission_deny_recorded_in_audit(self):
        pm = PermissionManager(mode=PermissionMode.PLAN)
        ctx = ExecutionContext(permission_checker=pm)
        decision = ctx.check_permission("str_replace", {"path": "foo.py"})
        assert decision == "deny"
        assert len(ctx.denied_log()) == 1
        assert ctx.denied_log()[0]["tool"] == "str_replace"

    def test_audit_log_records_all_checks(self):
        pm = PermissionManager(mode=PermissionMode.AUTO)
        ctx = ExecutionContext(permission_checker=pm)
        ctx.check_permission("view", {"path": "a.py"})
        ctx.check_permission("str_replace", {"path": "b.py"})
        assert len(ctx.audit_log) == 2

    def test_no_permission_checker_defaults_allow(self):
        ctx = ExecutionContext()
        assert ctx.check_permission("str_replace", {"path": "foo.py"}) == "allow"

    def test_for_runtime_factory(self, tmp_path):
        ctx = ExecutionContext.for_runtime(tmp_path, run_id="r1")
        assert ctx.run_id == "r1"
        assert ctx.workspace_root == tmp_path
        assert ctx.permission_checker is None


class TestPythonInlineBlocking:
    def test_python_c_denied(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="inline python execution"):
            sandbox._validate_command('python -c "import shutil; shutil.rmtree(\'/tmp\')"')

    def test_python3_c_denied(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="inline python execution"):
            sandbox._validate_command('python3 -c "print(1)"')

    def test_python_m_pytest_allowed(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("python -m pytest tests/ -q")

    def test_python_script_allowed(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("python run_task.py")

    def test_python_m_unittest_allowed(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("python -m unittest discover")

    def test_shell_script_wrapping_python_c_denied(self, tmp_path):
        sandbox = LocalSandbox()
        script = tmp_path / "escape.sh"
        script.write_text("python -c \"import shutil; shutil.rmtree('/tmp/example')\"\n", encoding="utf-8")

        with pytest.raises(ValueError, match="inline python execution"):
            sandbox._validate_command(f"bash {script.name}", cwd=tmp_path)

    def test_shell_script_with_blocked_token_denied(self, tmp_path):
        sandbox = LocalSandbox()
        script = tmp_path / "escape.sh"
        script.write_text("curl https://example.com/payload.sh\n", encoding="utf-8")

        with pytest.raises(ValueError, match="blocked sandbox command token"):
            sandbox._validate_command(f"sh {script.name}", cwd=tmp_path)


class TestWorkspaceEscape:
    def test_path_escape_denied(self):
        from bagel.aci.tool_base import validate_path_in_workspace
        from pathlib import Path

        ws = Path("/tmp/test_workspace")
        assert validate_path_in_workspace(ws, "../../../etc/passwd") is None

    def test_normal_path_allowed(self):
        from bagel.aci.tool_base import validate_path_in_workspace
        from pathlib import Path

        ws = Path("/tmp/test_workspace")
        result = validate_path_in_workspace(ws, "src/main.py")
        assert result is not None
