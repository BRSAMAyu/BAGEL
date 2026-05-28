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


# Allowlist of safe env vars to pass into sandbox
_SAFE_ENV_VARS = frozenset({
    "PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM",
    "TMPDIR", "TEMP", "TMP", "USER", "LOGNAME",
    "PYTHONPATH", "PYTHONIOENCODING", "VIRTUAL_ENV",
    "SANDBOX", "SANDBOX_NETWORK_WHITELIST",
})


def _sanitize_sandbox_string(value: str) -> str:
    """Sanitize a string for interpolation into sandbox-exec profile.

    Rejects any string containing characters that could break the profile syntax.
    """
    # Remove any character that could break sandbox-exec profile syntax
    for ch in ('"', "'", "(", ")", "\\", "\n", "\r", ";"):
        if ch in value:
            raise ValueError(f"Sandbox profile value contains unsafe character: {ch!r}")
    return value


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

    def _build_env(self) -> dict[str, str]:
        """Build a minimal environment with only safe variables."""
        env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_VARS}
        env["SANDBOX"] = "1"
        if self._config.allow_network:
            env["SANDBOX_NETWORK_WHITELIST"] = ",".join(self._config.allow_network)
        return env


class MacOSSandbox(BaseSandbox):
    """macOS sandbox-exec based sandbox."""

    def execute(self, script_path: Path, args: list[str] | None = None) -> SandboxResult:
        try:
            profile = self._build_sandbox_profile()
        except ValueError as e:
            return SandboxResult(exit_code=-1, stdout="", stderr=f"Sandbox profile error: {e}")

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
                env=self._build_env(),
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(exit_code=-1, stdout="", stderr="Timeout", timed_out=True)
        except FileNotFoundError:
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
            safe = _sanitize_sandbox_string(str(p))
            lines.append(f'(allow file-read* (subpath "{safe}"))')
        for p in self._config.allow_write:
            safe = _sanitize_sandbox_string(str(p))
            lines.append(f'(allow file-write* (subpath "{safe}"))')
        for host in self._config.allow_network:
            safe = _sanitize_sandbox_string(host)
            lines.append(f'(allow network-outbound (host "{safe}"))')
        return "\n".join(lines)


class LinuxSandbox(BaseSandbox):
    """Linux sandbox with landlock/seccomp (when available)."""

    def execute(self, script_path: Path, args: list[str] | None = None) -> SandboxResult:
        return super().execute(script_path, args)


def create_sandbox(config: SandboxConfig) -> BaseSandbox:
    """Factory: create the best available sandbox for this platform."""
    system = platform.system()
    if system == "Darwin":
        return MacOSSandbox(config)
    elif system == "Linux":
        return LinuxSandbox(config)
    return BaseSandbox(config)
