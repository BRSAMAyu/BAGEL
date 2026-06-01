"""Docker-based sandbox with proper isolation and resource limits.

This is the production-grade sandbox for benchmark and auto mode execution.
It provides:
  - argv-style execution (no shell wrapping)
  - network isolation (--network=none by default)
  - CPU, memory, and PID limits
  - read-only repo baseline mount with writable overlay
  - tmpfs for temporary files
  - environment whitelist
  - proper signal handling (SIGTERM -> SIGKILL)
  - output size capping
  - artifact export
"""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from bagel.platform import build_sandbox_provenance
from bagel.sandbox.command_runner import CommandResult, LocalSandbox, ResourceLimits


class DockerSandbox(LocalSandbox):
    """Docker-backed sandbox with real containerization.

    Modes:
      safe:       no network, no host mounts except workspace overlay
      balanced:   package install allowed through controlled proxy
      benchmark:  exact benchmark docker image
      trusted:    user-approved network and commands
    """

    def __init__(
        self,
        image: str = "python:3.11-slim",
        mode: str = "safe",
        cpus: float = 2.0,
        memory_mb: int = 2048,
        pids_limit: int = 256,
        timeout_grace: int = 5,
        max_output_bytes: int = 1_000_000,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.image = image
        self.mode = mode
        self.cpus = cpus
        self.memory_mb = memory_mb
        self.pids_limit = pids_limit
        self.timeout_grace = timeout_grace
        self.max_output_bytes = max_output_bytes

    def _build_docker_argv(
        self,
        command: str,
        cwd: Path,
        *,
        env_overrides: dict[str, str] | None = None,
        network_enabled: bool = False,
        resource_limits: ResourceLimits | None = None,
    ) -> list[str]:
        """Build docker run command as argv list (no shell)."""
        argv = ["docker", "run", "--rm"]

        # Network isolation
        if not network_enabled and self.mode != "trusted":
            argv.append("--network=none")

        # Resource limits
        cpus = self.cpus
        memory_mb = self.memory_mb
        pids_limit = self.pids_limit
        if resource_limits:
            if resource_limits.cpu_seconds:
                cpus = min(cpus, resource_limits.cpu_seconds / 60.0)
            if resource_limits.memory_mb:
                memory_mb = min(memory_mb, resource_limits.memory_mb)
        argv.extend(["--cpus", str(cpus)])
        argv.extend(["--memory", f"{memory_mb}m"])
        argv.extend(["--pids-limit", str(pids_limit)])

        # Workspace mount
        workspace_mount = f"{cwd.resolve()}:/workspace"
        argv.extend(["-v", workspace_mount])
        argv.extend(["-w", "/workspace"])

        # Read-only baseline mount if available
        git_dir = cwd / ".git"
        if git_dir.exists():
            argv.extend(["-v", f"{git_dir.resolve()}:/workspace/.git:ro"])

        # tmpfs for temp
        argv.extend(["--tmpfs", "/tmp:size=100m"])

        # Environment
        env_whitelist = {"PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED"}
        if env_overrides:
            for key, value in env_overrides.items():
                argv.extend(["-e", f"{key}={value}"])
        for key in env_whitelist:
            if key in os.environ and key not in (env_overrides or {}):
                argv.extend(["-e", f"{key}={os.environ[key]}"])

        # Isolated cache
        argv.extend(["-e", "PYTHONPYCACHEPREFIX=/workspace/.pycache_isolated"])
        argv.extend(["-e", "XDG_CACHE_HOME=/workspace/.cache_isolated"])

        argv.append(self.image)
        try:
            argv.extend(shlex.split(command))
        except ValueError as exc:
            raise ValueError(f"invalid docker sandbox command: {exc}") from exc
        return argv

    def run_command(
        self,
        command: str,
        cwd: Path,
        timeout: int,
        logs_dir: Path | None = None,
        *,
        env_overrides: dict[str, str] | None = None,
        network_enabled: bool = False,
        resource_limits: ResourceLimits | None = None,
    ) -> CommandResult:
        if self.mode == "trusted":
            network_enabled = True

        # Validate command against blocklist/allowed-list (inherited from LocalSandbox)
        self._validate_command(command, cwd=cwd)

        argv = self._build_docker_argv(
            command, cwd,
            env_overrides=env_overrides,
            network_enabled=network_enabled,
            resource_limits=resource_limits,
        )
        return self._execute_docker(
            argv,
            cwd,
            timeout,
            logs_dir,
            network_enabled=network_enabled,
        )

    def _execute_docker(
        self,
        argv: list[str],
        cwd: Path,
        timeout: int,
        logs_dir: Path | None = None,
        *,
        network_enabled: bool = False,
    ) -> CommandResult:
        """Execute docker command with proper signal handling and output capping."""
        import time as _time
        started = _time.monotonic()
        command_str = " ".join(argv)
        log_path = ""
        if logs_dir:
            logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = str(tempfile.mktemp(suffix=".log", dir=logs_dir))

        base_provenance = dict(
            backend="docker",
            permission_profile=self.permission_profile,
            network_enabled=network_enabled,
            platform_info=self._platform_adapter.info.as_provenance(),
        )

        try:
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
            )
        except FileNotFoundError:
            return CommandResult(
                command=command_str,
                cwd=str(cwd),
                exit_code=-1,
                stdout="",
                stderr="docker command not found. Is Docker installed and running?",
                duration_ms=int((_time.monotonic() - started) * 1000),
                log_path=log_path,
                provenance=build_sandbox_provenance(
                    terminal_reason="backend_unavailable",
                    backend_available=False,
                    backend_reason="docker_not_found",
                    **base_provenance,
                ),
            )

        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Graceful shutdown: SIGTERM first, then SIGKILL
            proc.terminate()
            try:
                stdout, stderr = proc.communicate(timeout=self.timeout_grace)
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
            stdout_str = stdout.decode("utf-8", errors="replace") if stdout else ""
            stderr_str = stderr.decode("utf-8", errors="replace") if stderr else ""
            self._write_log(log_path, stdout_str, stderr_str)
            return CommandResult(
                command=command_str,
                cwd=str(cwd),
                exit_code=-1,
                stdout=stdout_str[:self.max_output_bytes],
                stderr=f"Timeout after {timeout}s\n{stderr_str}",
                duration_ms=int((_time.monotonic() - started) * 1000),
                timed_out=True,
                log_path=log_path,
                provenance=build_sandbox_provenance(
                    terminal_reason="timeout",
                    **base_provenance,
                ),
            )

        stdout_str = stdout.decode("utf-8", errors="replace") if stdout else ""
        stderr_str = stderr.decode("utf-8", errors="replace") if stderr else ""

        # Cap output
        stdout_str = stdout_str[:self.max_output_bytes]
        stderr_str = stderr_str[:self.max_output_bytes]

        from bagel.security.secret_redaction import redact_secrets
        redacted_stdout = redact_secrets(stdout_str)
        redacted_stderr = redact_secrets(stderr_str)

        self._write_log(log_path, redacted_stdout, redacted_stderr)
        return CommandResult(
            command=command_str,
            cwd=str(cwd),
            exit_code=proc.returncode or 0,
            stdout=redacted_stdout,
            stderr=redacted_stderr,
            duration_ms=int((_time.monotonic() - started) * 1000),
            log_path=log_path,
            provenance=build_sandbox_provenance(
                terminal_reason="completed" if (proc.returncode or 0) == 0 else "nonzero_exit",
                **base_provenance,
            ),
        )

    @staticmethod
    def _write_log(log_path: str, stdout: str, stderr: str) -> None:
        if not log_path:
            return
        try:
            Path(log_path).write_text(
                f"=== STDOUT ===\n{stdout}\n\n=== STDERR ===\n{stderr}\n",
                encoding="utf-8",
            )
        except Exception:
            pass

    def check_docker_available(self) -> tuple[bool, str]:
        """Check if Docker is available and running."""
        try:
            result = subprocess.run(
                ["docker", "info"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                return True, "Docker available"
            return False, f"Docker returned exit code {result.returncode}"
        except FileNotFoundError:
            return False, "Docker not installed"
        except subprocess.TimeoutExpired:
            return False, "Docker check timed out"
        except Exception as exc:
            return False, str(exc)
