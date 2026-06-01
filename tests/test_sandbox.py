"""Tests for sandbox: LocalSandbox, signal quality labeling, command validation, env isolation."""
from __future__ import annotations

from pathlib import Path

import pytest

from bagel.sandbox.command_runner import (
    CommandResult,
    LocalSandbox,
    ResourceLimits,
)
from bagel.repo.workspace import WorkspaceManager


# ---------------------------------------------------------------------------
# LocalSandbox creation
# ---------------------------------------------------------------------------

class TestLocalSandboxCreation:
    def test_default_creation(self):
        sandbox = LocalSandbox()
        assert sandbox.whitelist_mode is False
        assert sandbox.command_whitelist == sandbox.allowed_executables

    def test_whitelist_mode(self):
        sandbox = LocalSandbox(whitelist_mode=True, command_whitelist={"python3"})
        assert sandbox.whitelist_mode is True
        assert sandbox.command_whitelist == frozenset({"python3"})

    def test_whitelist_mode_default_whitelist(self):
        sandbox = LocalSandbox(whitelist_mode=True)
        assert sandbox.command_whitelist == sandbox.allowed_executables

    def test_default_allowed_executables(self):
        sandbox = LocalSandbox()
        assert "python" in sandbox.allowed_executables
        assert "python3" in sandbox.allowed_executables
        assert "pytest" in sandbox.allowed_executables
        assert "git" in sandbox.allowed_executables


# ---------------------------------------------------------------------------
# Signal quality labeling
# ---------------------------------------------------------------------------

class TestSignalQualityLabeling:
    def _make_result(self, exit_code=0, stdout="", stderr="", timed_out=False):
        return CommandResult(
            command="pytest",
            cwd="/tmp",
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=100,
            timed_out=timed_out,
        )

    def test_exit_code_zero_is_valid_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(exit_code=0, stdout="all passed")
        assert sandbox.label_signal_quality(result, "pytest") == "valid_signal"

    def test_timeout_is_noisy_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(exit_code=124, timed_out=True)
        assert sandbox.label_signal_quality(result, "pytest") == "noisy_signal"

    def test_assertion_error_is_valid_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="E   AssertionError: expected 5, got 3\nassert x == 5",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "valid_signal"

    def test_import_error_is_environment_error(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="ImportError: No module named 'nonexistent'",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "environment_error"

    def test_module_not_found_is_environment_error(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="ModuleNotFoundError: No module named 'foo'",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "environment_error"

    def test_flaky_pattern_is_noisy_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="resource temporarily unavailable: connection refused",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "noisy_signal"

    def test_empty_output_is_insufficient_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(exit_code=1, stdout="   ", stderr="  ")
        assert sandbox.label_signal_quality(result, "pytest") == "insufficient_signal"

    def test_generic_failure_is_valid_signal(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="something went wrong with the data processing",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "valid_signal"

    def test_syntax_error_is_environment_error(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="SyntaxError: invalid syntax",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "environment_error"

    def test_setup_error_is_environment_error(self):
        sandbox = LocalSandbox()
        result = self._make_result(
            exit_code=1,
            stderr="error: setup script failed, pip install required",
        )
        assert sandbox.label_signal_quality(result, "pytest") == "environment_error"


# ---------------------------------------------------------------------------
# Command validation
# ---------------------------------------------------------------------------

class TestCommandValidation:
    def test_blocks_rm_command(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("rm -rf /")

    def test_blocks_mkfs_command(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("mkfs /dev/sda1")

    def test_blocks_curl(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("curl http://example.com")

    def test_blocks_wget(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("wget http://example.com")

    def test_blocks_shutdown(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("shutdown -h now")

    def test_blocks_dd(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("dd if=/dev/zero of=/dev/sda")

    def test_allows_python(self):
        sandbox = LocalSandbox()
        # Should not raise
        sandbox._validate_command("python -m pytest")

    def test_allows_pytest_verbose_capture_flags(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("python -m pytest -xvs tests/test_sample.py")

    def test_allows_pytest(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("pytest tests/")

    def test_allows_git(self):
        sandbox = LocalSandbox()
        sandbox._validate_command("git status")

    def test_blocks_unknown_executable(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="not whitelisted"):
            sandbox._validate_command("unknown_executable --flag")

    def test_whitelist_mode_allows_only_whitelisted(self):
        sandbox = LocalSandbox(whitelist_mode=True, command_whitelist={"python3"})
        # Should not raise
        sandbox._validate_command("python3 script.py")
        # Should raise
        with pytest.raises(ValueError, match="not in whitelist"):
            sandbox._validate_command("pytest tests/")

    def test_whitelist_mode_still_blocks_destructive(self):
        """Blocklist is always enforced even in whitelist mode."""
        sandbox = LocalSandbox(whitelist_mode=True)
        with pytest.raises(ValueError, match="blocked"):
            sandbox._validate_command("rm -rf /")

    def test_empty_command_rejected(self):
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="empty"):
            sandbox._validate_command("")


# ---------------------------------------------------------------------------
# Patch application
# ---------------------------------------------------------------------------

class TestPatchApplication:
    def test_apply_patch_accepts_unified_diff_without_terminal_newline(self, tmp_path: Path):
        sandbox = LocalSandbox()
        (tmp_path / "target.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        sandbox.run_command("git init -q", tmp_path, timeout=10)
        sandbox.run_command("git add target.py", tmp_path, timeout=10)
        sandbox.run_command("git commit -q -m init", tmp_path, timeout=10)

        patch = """--- a/target.py
+++ b/target.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2"""

        result = sandbox.apply_patch(patch, tmp_path)

        assert result.exit_code == 0
        assert "return 2" in (tmp_path / "target.py").read_text(encoding="utf-8")

    def test_export_patch_filters_sandbox_profile_noise(self, tmp_path: Path):
        workspace = tmp_path / "repo"
        workspace.mkdir()
        (workspace / "target.py").write_text("VALUE = 1\n", encoding="utf-8")
        sandbox_dir = workspace / ".sandbox_profiles"
        sandbox_dir.mkdir()
        (sandbox_dir / "seatbelt.sb").write_text("(version 1)\n", encoding="utf-8")

        manager = WorkspaceManager(tmp_path / "runs")
        manager._ensure_git(workspace)
        manager._run_git(workspace, ["add", "-A"])
        manager._run_git(workspace, ["commit", "-m", "initial"])
        base = manager._run_git(workspace, ["rev-parse", "HEAD"]).stdout.strip()

        (workspace / "target.py").write_text("VALUE = 2\n", encoding="utf-8")
        (sandbox_dir / "seatbelt_2.sb").write_text("(version 1)\n", encoding="utf-8")
        manager._run_git(workspace, ["add", "-f", ".sandbox_profiles/seatbelt_2.sb"])
        manager._run_git(workspace, ["commit", "-m", "sandbox noise plus source"])

        exported = manager.export_patch(workspace, tmp_path / "final.patch", base_ref=base)

        assert "target.py" in exported
        assert ".sandbox_profiles" not in exported


# ---------------------------------------------------------------------------
# Environment hash
# ---------------------------------------------------------------------------

class TestEnvironmentHash:
    def test_compute_env_hash_returns_string(self, tmp_path: Path):
        sandbox = LocalSandbox()
        h = sandbox.compute_env_hash(tmp_path)
        assert isinstance(h, str)
        assert len(h) == 64  # SHA-256 hex digest

    def test_compute_env_hash_deterministic(self, tmp_path: Path):
        sandbox = LocalSandbox()
        h1 = sandbox.compute_env_hash(tmp_path)
        h2 = sandbox.compute_env_hash(tmp_path)
        assert h1 == h2

    def test_compute_env_hash_includes_requirements(self, tmp_path: Path):
        sandbox = LocalSandbox()
        h_empty = sandbox.compute_env_hash(tmp_path)
        (tmp_path / "requirements.txt").write_text("pytest\n", encoding="utf-8")
        h_with_req = sandbox.compute_env_hash(tmp_path)
        assert h_empty != h_with_req


# ---------------------------------------------------------------------------
# ResourceLimits
# ---------------------------------------------------------------------------

class TestResourceLimits:
    def test_defaults(self):
        rl = ResourceLimits()
        assert rl.cpu_seconds == 120
        assert rl.memory_mb == 2048

    def test_custom_values(self):
        rl = ResourceLimits(cpu_seconds=60, memory_mb=512)
        assert rl.cpu_seconds == 60
        assert rl.memory_mb == 512


# ---------------------------------------------------------------------------
# Isolated environment
# ---------------------------------------------------------------------------

class TestIsolatedEnv:
    def test_sets_python_pycache_prefix(self, tmp_path: Path):
        sandbox = LocalSandbox()
        env = sandbox._isolated_env(tmp_path, network=False)
        assert env["PYTHONPYCACHEPREFIX"] == str(tmp_path / ".pycache_isolated")

    def test_blocks_network_by_default(self, tmp_path: Path):
        sandbox = LocalSandbox()
        env = sandbox._isolated_env(tmp_path, network=False)
        assert env["http_proxy"] == "127.0.0.1:1"
        assert env["https_proxy"] == "127.0.0.1:1"
        assert env["HTTP_PROXY"] == "127.0.0.1:1"
        assert env["HTTPS_PROXY"] == "127.0.0.1:1"

    def test_network_enabled_no_proxy_blocking(self, tmp_path: Path):
        sandbox = LocalSandbox()
        env = sandbox._isolated_env(tmp_path, network=True)
        # When network is enabled, proxy-blocking vars should NOT be set
        assert env.get("http_proxy") != "127.0.0.1:1"
        assert env.get("HTTP_PROXY") != "127.0.0.1:1"

    def test_backward_compatible_isolated_env(self, tmp_path: Path):
        sandbox = LocalSandbox()
        env = sandbox.isolated_env(tmp_path)
        assert "PYTHONPYCACHEPREFIX" in env
        assert env["http_proxy"] == "127.0.0.1:1"

    def test_run_command_returns_unified_provenance(self, tmp_path: Path):
        sandbox = LocalSandbox(permission_profile="safe_mode")
        script = tmp_path / "_hello.py"
        script.write_text("print('hello')\n", encoding="utf-8")

        result = sandbox.run_command(f"python {script}", tmp_path, timeout=10)

        assert result.provenance["backend"]
        assert result.provenance["permission_profile"] == "safe_mode"
        assert result.provenance["network_policy"] == "blocked_external"
        assert result.provenance["terminal_reason"] == "completed"


class TestApplyPatchEdgeCases:
    def test_empty_patch_result_has_required_command_fields(self, tmp_path: Path):
        sandbox = LocalSandbox()
        result = sandbox.apply_patch("", tmp_path)

        assert result.exit_code == 1
        assert result.command == "git apply"
        assert result.cwd == str(tmp_path)

    def test_already_applied_patch_is_success(self, tmp_path: Path):
        sandbox = LocalSandbox()
        (tmp_path / "target.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        sandbox.run_command("git init -q", tmp_path, timeout=10)
        sandbox.run_command("git add target.py", tmp_path, timeout=10)
        sandbox.run_command("git commit -q -m init", tmp_path, timeout=10)

        patch = """--- a/target.py
+++ b/target.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2
"""
        first = sandbox.apply_patch(patch, tmp_path)
        second = sandbox.apply_patch(patch, tmp_path)

        assert first.exit_code == 0
        assert second.exit_code == 0
        assert "return 2" in (tmp_path / "target.py").read_text(encoding="utf-8")

    def test_workspace_absolute_patch_paths_are_normalized(self, tmp_path: Path):
        sandbox = LocalSandbox()
        target = tmp_path / "target.py"
        target.write_text("def f():\n    return 1\n", encoding="utf-8")
        sandbox.run_command("git init -q", tmp_path, timeout=10)
        sandbox.run_command("git add target.py", tmp_path, timeout=10)
        sandbox.run_command("git commit -q -m init", tmp_path, timeout=10)

        patch = f"""diff --git {target} {target}
--- {target}
+++ {target}
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2
"""
        result = sandbox.apply_patch(patch, tmp_path)

        assert result.exit_code == 0
        assert "return 2" in target.read_text(encoding="utf-8")
