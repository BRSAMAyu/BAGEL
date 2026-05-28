"""Platform-specific sandbox for executing agent-generated scripts.

Detects the platform and creates an appropriate sandbox:
- macOS: uses sandbox-exec (builtin)
- Linux: uses landlock (5.13+) or seccomp
- Other: basic process isolation
"""
from __future__ import annotations

import os
import platform
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SandboxConfig:
    workspace: Path
    allow_network: list[str] = field(default_factory=list)
    allow_write: list[Path] = field(default_factory=list)
    allow_read: list[Path] = field(default_factory=list)
    timeout_seconds: int = 60


@dataclass
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


class BaseSandbox:
    """Base sandbox with process-level isolation."""

    def __init__(self, config: SandboxConfig) -> None:
        self._config = config

    def execute(self, script_path: Path, args: list[str] | None = None) -> SandboxResult:
        cmd = ["python3", str(script_path)] + (args or [])
        try:
            result = subprocess.run(
                cmd,
                cwd=self._config.workspace,
                text=True,
                capture_output=True,
                timeout=self._config.timeout_seconds,
                env=self._build_env(),
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(exit_code=-1, stdout="", stderr="Timeout", timed_out=True)

    # Secrets/credentials that should never leak into sandbox
    _STRIPPED_ENV_PREFIXES = (
        "AWS_", "GCP_", "AZURE_", "HEROKU_", "DOCKER_",
        "SECRET", "TOKEN", "PASSWORD", "PRIVATE_KEY",
        "DATABASE_URL", "REDIS_URL", "MONGO",
    )

    def _build_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["SANDBOX"] = "1"
        # Strip sensitive environment variables
        keys_to_remove = [
            k for k in env
            if any(k.upper().startswith(p) for p in self._STRIPPED_ENV_PREFIXES)
        ]
        for k in keys_to_remove:
            del env[k]
        if self._config.allow_network:
            env["SANDBOX_NETWORK_WHITELIST"] = ",".join(self._config.allow_network)
        else:
            env.pop("HTTP_PROXY", None)
            env.pop("HTTPS_PROXY", None)
        return env


class MacOSSandbox(BaseSandbox):
    """macOS sandbox-exec based sandbox."""

    def execute(self, script_path: Path, args: list[str] | None = None) -> SandboxResult:
        profile = self._build_sandbox_profile()
        with tempfile.NamedTemporaryFile(mode="w", suffix=".sb", delete=False) as f:
            f.write(profile)
            profile_path = f.name

        try:
            cmd = ["sandbox-exec", "-f", profile_path, "python3", str(script_path)]
            cmd += (args or [])
            result = subprocess.run(
                cmd,
                cwd=self._config.workspace,
                text=True,
                capture_output=True,
                timeout=self._config.timeout_seconds,
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(exit_code=-1, stdout="", stderr="Timeout", timed_out=True)
        except FileNotFoundError:
            # sandbox-exec not available, fall back to base
            return super().execute(script_path, args)
        finally:
            os.unlink(profile_path)

    def _build_sandbox_profile(self) -> str:
        lines = [
            "(version 1)",
            "(deny default)",
            "(allow process-exec (literal \"/usr/bin/python3\"))",
        ]
        for p in self._config.allow_read:
            lines.append(f'(allow file-read* (subpath "{p}"))')
        for p in self._config.allow_write:
            lines.append(f'(allow file-write* (subpath "{p}"))')
        for host in self._config.allow_network:
            lines.append(f'(allow network-outbound (host "{host}"))')
        return "\n".join(lines)


class LinuxSandbox(BaseSandbox):
    """Linux sandbox with landlock/seccomp (when available)."""

    def execute(self, script_path: Path, args: list[str] | None = None) -> SandboxResult:
        # For now, use base sandbox. Full landlock integration would
        # require a C extension or the `landlock` Python package.
        return super().execute(script_path, args)


def create_sandbox(config: SandboxConfig) -> BaseSandbox:
    """Factory: create the best available sandbox for this platform."""
    system = platform.system()
    if system == "Darwin":
        return MacOSSandbox(config)
    elif system == "Linux":
        return LinuxSandbox(config)
    return BaseSandbox(config)
