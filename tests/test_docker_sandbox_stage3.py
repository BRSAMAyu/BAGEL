"""Tests for Stage 3: Real DockerSandbox implementation."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bagel.sandbox.docker_runner import DockerSandbox
from bagel.sandbox.command_runner import CommandResult, ResourceLimits


class TestDockerSandboxArgv:
    def test_build_argv_no_shell_wrapping(self, tmp_path):
        sandbox = DockerSandbox(mode="safe")
        argv = sandbox._build_docker_argv("echo hello", tmp_path)
        assert argv[0] == "docker"
        assert argv[1] == "run"
        assert "--rm" in argv
        assert argv[-2:] == ["echo", "hello"]
        assert "/bin/sh" not in argv
        assert "-c" not in argv

    def test_network_none_in_safe_mode(self, tmp_path):
        sandbox = DockerSandbox(mode="safe")
        argv = sandbox._build_docker_argv("echo", tmp_path)
        assert "--network=none" in argv

    def test_network_enabled_in_trusted_mode(self, tmp_path):
        sandbox = DockerSandbox(mode="trusted")
        argv = sandbox._build_docker_argv("echo", tmp_path, network_enabled=False)
        assert "--network=none" not in argv

    def test_resource_limits(self, tmp_path):
        sandbox = DockerSandbox(cpus=1.0, memory_mb=512, pids_limit=64)
        argv = sandbox._build_docker_argv("echo", tmp_path)
        assert "--cpus" in argv
        cpus_idx = argv.index("--cpus")
        assert argv[cpus_idx + 1] == "1.0"
        assert "--memory" in argv
        mem_idx = argv.index("--memory")
        assert argv[mem_idx + 1] == "512m"
        assert "--pids-limit" in argv

    def test_workspace_mount(self, tmp_path):
        sandbox = DockerSandbox()
        argv = sandbox._build_docker_argv("echo", tmp_path)
        assert any("/workspace" in arg for arg in argv)
        assert "-w" in argv

    def test_tmpfs_mount(self, tmp_path):
        sandbox = DockerSandbox()
        argv = sandbox._build_docker_argv("echo", tmp_path)
        assert "--tmpfs" in argv

    def test_env_whitelist(self, tmp_path):
        sandbox = DockerSandbox()
        argv = sandbox._build_docker_argv("echo", tmp_path, env_overrides={"MY_VAR": "test"})
        assert any("MY_VAR=test" in arg for arg in argv)

    def test_custom_image(self, tmp_path):
        sandbox = DockerSandbox(image="custom:latest")
        assert sandbox.image == "custom:latest"
        argv = sandbox._build_docker_argv("echo", tmp_path)
        img_idx = argv.index("custom:latest")
        assert img_idx > 0


class TestDockerSandboxModes:
    def test_safe_mode_default(self):
        sandbox = DockerSandbox()
        assert sandbox.mode == "safe"

    def test_balanced_mode(self):
        sandbox = DockerSandbox(mode="balanced")
        assert sandbox.mode == "balanced"

    def test_benchmark_mode(self):
        sandbox = DockerSandbox(mode="benchmark", image="swebench:latest")
        assert sandbox.image == "swebench:latest"

    def test_trusted_mode_network(self, tmp_path):
        sandbox = DockerSandbox(mode="trusted")
        argv = sandbox._build_docker_argv("curl example.com", tmp_path, network_enabled=False)
        assert "--network=none" not in argv


class TestDockerAvailability:
    def test_check_docker_available_no_docker(self):
        sandbox = DockerSandbox()
        with patch("subprocess.run", side_effect=FileNotFoundError):
            ok, msg = sandbox.check_docker_available()
            assert ok is False
            assert "not installed" in msg

    def test_check_docker_available_running(self):
        sandbox = DockerSandbox()
        mock_result = MagicMock()
        mock_result.returncode = 0
        with patch("subprocess.run", return_value=mock_result):
            ok, msg = sandbox.check_docker_available()
            assert ok is True


class TestDockerOutputCapping:
    def test_max_output_bytes_default(self):
        sandbox = DockerSandbox()
        assert sandbox.max_output_bytes == 1_000_000

    def test_signal_handling_timeout(self, tmp_path):
        sandbox = DockerSandbox(timeout_grace=1)
        import subprocess
        mock_proc = MagicMock()
        mock_proc.communicate.side_effect = [
            subprocess.TimeoutExpired(cmd="docker", timeout=10),
            (b"out", b"err"),
        ]
        mock_proc.returncode = -1
        with patch.object(sandbox, "_validate_command"), \
             patch("subprocess.Popen", return_value=mock_proc):
            result = sandbox.run_command("sleep 999", tmp_path, timeout=1)
            assert result.timed_out is True
            assert "Timeout" in result.stderr


class TestPatchNoForbiddenFiles:
    def test_patch_no_forbidden_default_true(self, tmp_path):
        """When patch doesn't apply, defaults to True (no forbidden check needed)."""
        from bagel.evaluation.metrics import compute_single_run_metrics
        import json
        metrics_path = tmp_path / "metrics.json"
        metrics_path.write_text(json.dumps({"patch_no_forbidden_files": True}))
        result = compute_single_run_metrics(tmp_path)
        assert result["patch_no_forbidden_files"] is True
