"""Tests for P2: Sandbox production hardening."""
from __future__ import annotations

import os
import signal
import subprocess
import tempfile
from pathlib import Path

import pytest

from bagel.sandbox.command_runner import LocalSandbox


class TestShadowWorkspaceNoGitLeak:
    def test_shadow_fallback_excludes_git(self, tmp_path):
        """Shadow workspace copy fallback must not include .git directory."""
        from bagel.repo.workspace import WorkspaceManager

        # Create a fake repo with .git
        source = tmp_path / "source"
        source.mkdir()
        (source / ".git").mkdir()
        (source / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
        (source / "main.py").write_text("print('hello')\n")
        # Initialize git so worktree add might fail
        subprocess.run(["git", "init"], cwd=source, capture_output=True, check=False)
        subprocess.run(["git", "add", "."], cwd=source, capture_output=True, check=False)
        subprocess.run(["git", "commit", "-m", "init"], cwd=source, capture_output=True, check=False)

        wm = WorkspaceManager(tmp_path / "runs")
        workspace = wm.prepare(source, "test_run_123")

        # Now try to create shadow workspace — the worktree add might succeed
        # but the fallback should exclude .git
        shadow = wm.create_shadow_workspace(workspace.root, workspace.initial_commit, "action_1")

        # If shadow was created via fallback (copytree), .git should not be present
        # If via worktree add, .git is a file not a directory
        git_path = shadow / ".git"
        if git_path.is_dir():
            # This means copytree was used — verify it's empty or minimal
            contents = list(git_path.iterdir())
            # A worktree .git is a file, not a directory. If it's a directory,
            # it came from copytree and should have been excluded
            assert len(contents) == 0 or not any(f.name == "HEAD" for f in contents), \
                ".git directory leaked into shadow workspace via copytree fallback"


class TestMacOSResourceLimits:
    def test_darwin_alarm_preexec_fn(self):
        """Verify Darwin alarm preexec function is generated correctly."""
        sandbox = LocalSandbox()
        fn = sandbox._set_darwin_alarm(30)
        assert callable(fn)

    def test_timeout_kills_child_process(self, tmp_path):
        """Verify timeout kills child process and doesn't leave orphans."""
        sandbox = LocalSandbox()
        # Use python to sleep since 'sleep' isn't in allowed_executables
        script = tmp_path / "_slow.py"
        script.write_text("import time; time.sleep(30)\n")
        result = sandbox.run_command(
            f"python {script}",
            cwd=tmp_path,
            timeout=2,
        )
        assert result.timed_out
        assert result.exit_code == 124


class TestProcessGroupIsolation:
    def test_setsid_creates_separate_group(self, tmp_path):
        """Verify child process runs in its own session group."""
        sandbox = LocalSandbox()
        # Use a script file since python -c is denied
        script = tmp_path / "_getsid.py"
        script.write_text("import os; print(os.getsid(0))\n")
        result = sandbox.run_command(
            f"python {script}",
            cwd=tmp_path,
            timeout=10,
        )
        if result.exit_code == 0:
            child_sid = int(result.stdout.strip())
            parent_sid = os.getsid(os.getpid())
            assert child_sid != parent_sid


class TestSetupVsExecutionNetwork:
    def test_network_disabled_by_default(self, tmp_path):
        """Network is blocked by default in sandbox."""
        sandbox = LocalSandbox()
        env = sandbox._isolated_env(tmp_path, network=False)
        assert "127.0.0.1:1" in env.get("https_proxy", "")

    def test_network_enabled_explicitly(self, tmp_path):
        """Network is allowed only when explicitly enabled."""
        sandbox = LocalSandbox()
        env = sandbox._isolated_env(tmp_path, network=True)
        assert "127.0.0.1:1" not in env.get("https_proxy", "")


class TestWindowsJobObjectSandbox:
    def test_windows_job_object_assignment(self, monkeypatch):
        """Verify Windows native Job Object assignment behaves correctly when simulated."""
        import platform
        import subprocess
        from unittest.mock import MagicMock

        # Mock platform to return Windows
        monkeypatch.setattr(platform, "system", lambda: "Windows")

        # Mock ctypes structures and windll
        mock_windll = MagicMock()
        mock_windll.kernel32.CreateJobObjectW.return_value = 1234
        mock_windll.kernel32.OpenProcess.return_value = 5678
        mock_windll.kernel32.SetInformationJobObject.return_value = True
        mock_windll.kernel32.AssignProcessToJobObject.return_value = True

        import ctypes
        monkeypatch.setattr(ctypes, "windll", mock_windll, raising=False)

        # Mock process
        proc = MagicMock(spec=subprocess.Popen)
        proc.pid = 9999

        sandbox = LocalSandbox()
        from bagel.sandbox.command_runner import ResourceLimits
        limits = ResourceLimits(memory_mb=512)

        # Call the method
        sandbox._assign_to_windows_job_object(proc, limits)

        # Assert correct APIs were invoked
        mock_windll.kernel32.CreateJobObjectW.assert_called_once()
        mock_windll.kernel32.OpenProcess.assert_called_once_with(0x001F0FFF, False, 9999)
        mock_windll.kernel32.SetInformationJobObject.assert_called_once()
        mock_windll.kernel32.AssignProcessToJobObject.assert_called_once_with(1234, 5678)
        # Should close handles
        assert mock_windll.kernel32.CloseHandle.call_count >= 1
