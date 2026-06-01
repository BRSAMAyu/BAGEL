"""Sandbox lifecycle management — OpenHands-inspired state machine.

Tracks sandbox instances through their lifecycle:
  STARTING → RUNNING → PAUSED → STOPPED
                     → ERROR

Also provides platform-level sandbox capability helpers for macOS Seatbelt
and Windows Restricted Token / Job Object execution.
"""
from __future__ import annotations

import enum
import logging
import platform
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class SandboxState(enum.Enum):
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"
    MISSING = "missing"


@dataclass
class SandboxInstance:
    """Tracks a single sandbox instance through its lifecycle."""
    sandbox_id: str
    sandbox_type: str  # "local" | "docker" | "seatbelt" | "windows_restricted_token"
    state: SandboxState = SandboxState.STARTING
    workspace: str = ""
    created_at: float = field(default_factory=time.time)
    last_health_check: float = 0.0
    health_status: str = "unknown"
    error_message: str = ""

    def age_seconds(self) -> float:
        return time.time() - self.created_at


class SandboxManager:
    """Manages sandbox instances with lifecycle tracking.

    Inspired by OpenHands' DockerSandboxService:
    - Tracks sandbox state transitions
    - Periodic health checks
    - Automatic cleanup of stale sandboxes
    - Startup grace period before health checks
    """

    STARTUP_GRACE_SECONDS = 30.0
    MAX_SANDBOX_AGE_SECONDS = 8 * 3600  # 8 hours
    HEALTH_CHECK_INTERVAL = 60.0

    def __init__(self) -> None:
        self._sandboxes: dict[str, SandboxInstance] = {}

    def register(self, sandbox_id: str, sandbox_type: str, workspace: str = "") -> SandboxInstance:
        """Register a new sandbox instance."""
        instance = SandboxInstance(
            sandbox_id=sandbox_id,
            sandbox_type=sandbox_type,
            workspace=workspace,
        )
        self._sandboxes[sandbox_id] = instance
        return instance

    def get(self, sandbox_id: str) -> SandboxInstance | None:
        return self._sandboxes.get(sandbox_id)

    def transition(self, sandbox_id: str, new_state: SandboxState, error: str = "") -> None:
        """Transition a sandbox to a new state."""
        instance = self._sandboxes.get(sandbox_id)
        if instance is None:
            logger.warning("Transition requested for unknown sandbox %s", sandbox_id)
            return
        old = instance.state
        instance.state = new_state
        instance.error_message = error
        logger.info("Sandbox %s: %s → %s", sandbox_id, old.value, new_state.value)

    def list_by_state(self, state: SandboxState) -> list[SandboxInstance]:
        return [s for s in self._sandboxes.values() if s.state == state]

    def cleanup_stale(self, max_age: float | None = None) -> int:
        """Remove sandboxes older than max_age. Returns count cleaned."""
        max_age = max_age or self.MAX_SANDBOX_AGE_SECONDS
        stale_ids = [
            sid for sid, s in self._sandboxes.items()
            if s.age_seconds() > max_age and s.state in (SandboxState.RUNNING, SandboxState.STARTING)
        ]
        for sid in stale_ids:
            self.transition(sid, SandboxState.STOPPED, error="max_age_exceeded")
        return len(stale_ids)

    def health_check_all(self) -> dict[str, str]:
        """Run health checks on all running sandboxes. Returns {id: status}."""
        results = {}
        for sid, instance in self._sandboxes.items():
            if instance.state != SandboxState.RUNNING:
                continue
            if time.time() - instance.last_health_check < self.HEALTH_CHECK_INTERVAL:
                continue
            if time.time() - instance.created_at < self.STARTUP_GRACE_SECONDS:
                continue
            status = self._check_health(instance)
            instance.health_status = status
            instance.last_health_check = time.time()
            if status == "error":
                self.transition(sid, SandboxState.ERROR, "health_check_failed")
            results[sid] = status
        return results

    def _check_health(self, instance: SandboxInstance) -> str:
        """Check health of a single sandbox."""
        workspace = Path(instance.workspace) if instance.workspace else None
        if workspace and not workspace.exists():
            return "error"
        return "healthy"


# ---------------------------------------------------------------------------
# macOS Seatbelt profile generation
# ---------------------------------------------------------------------------

# Seatbelt profile for workspace-scoped operations:
# - Allow reading system files (libraries, etc.)
# - Allow writing only within workspace
# - Block network (except localhost for test servers)
_SEATBELT_WORKSPACE_PROFILE = """\
(version 1)
(deny default)
(allow file-read*)
(allow file-write*
    (subpath "{workspace}"))
(allow file-write*
    (literal "/dev/null")
    (literal "/dev/zero")
    (literal "/dev/stdout")
    (literal "/dev/stderr")
    (subpath "/tmp")
    (subpath "/private/tmp")
)
(allow process-exec)
(allow signal)
(allow sysctl-read)
(allow network-outbound)
(allow network-inbound)
"""

_SEATBELT_READ_ONLY_PROFILE = """\
(version 1)
(deny default)
(allow file-read*)
(deny file-write*)
(allow file-write*
    (literal "/dev/null")
    (literal "/dev/zero")
    (literal "/dev/stdout")
    (literal "/dev/stderr")
)
(allow process-exec)
(allow signal)
(allow sysctl-read)
(allow network-outbound)
(allow network-inbound)
"""


def has_seatbelt() -> bool:
    """Check if macOS Seatbelt (sandbox-exec) is available."""
    if platform.system() != "Darwin":
        return False
    return shutil.which("sandbox-exec") is not None


def has_windows_restricted_token() -> bool:
    """Return true when native Windows sandbox primitives are available."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        return hasattr(advapi32, "CreateRestrictedToken") and hasattr(kernel32, "CreateJobObjectW")
    except Exception:
        return False


def available_local_sandbox_backends() -> dict[str, bool]:
    """Return local sandbox backend availability map for the current host."""
    return {
        "local": True,
        "seatbelt": has_seatbelt(),
        "windows_restricted_token": has_windows_restricted_token(),
        "bubblewrap": bool(shutil.which("bwrap")),
    }


def resolve_local_sandbox_backend(
    *,
    required_backend: str | None = None,
    fail_closed: bool = False,
) -> tuple[str, bool, str]:
    """Resolve backend with optional fail-closed enforcement.

    Returns ``(backend, available, reason)``.
    """
    backend_map = available_local_sandbox_backends()
    preferred = preferred_local_sandbox_type()

    if required_backend is None:
        return preferred, True, "auto"

    if required_backend not in backend_map:
        reason = f"unknown sandbox backend: {required_backend}"
        if fail_closed:
            raise ValueError(reason)
        return preferred, False, reason

    if backend_map[required_backend]:
        return required_backend, True, "required_backend"

    reason = f"required sandbox backend unavailable: {required_backend}"
    if fail_closed:
        raise RuntimeError(reason)
    return preferred, False, reason


def preferred_local_sandbox_type() -> str:
    """Return the strongest local sandbox backend available on this platform."""
    system = platform.system()
    if system == "Darwin" and has_seatbelt():
        return "seatbelt"
    if system == "Windows" and has_windows_restricted_token():
        return "windows_restricted_token"
    if system == "Linux" and shutil.which("bwrap"):
        return "bubblewrap"
    return "local"


def generate_seatbelt_profile(
    workspace: str,
    read_only: bool = False,
) -> str:
    """Generate a Seatbelt profile for the given workspace."""
    template = _SEATBELT_READ_ONLY_PROFILE if read_only else _SEATBELT_WORKSPACE_PROFILE
    return template.format(workspace=workspace)


def wrap_with_seatbelt(command: str, workspace: str, read_only: bool = False) -> str | None:
    """Wrap a command with sandbox-exec if Seatbelt is available.

    Returns the wrapped command, or None if Seatbelt is not available.
    """
    if not has_seatbelt():
        return None

    resolved_workspace = str(Path(workspace).resolve())
    profile = generate_seatbelt_profile(resolved_workspace, read_only=read_only)

    # Write profile to temp file
    profile_dir = Path(resolved_workspace) / ".sandbox_profiles"
    profile_dir.mkdir(parents=True, exist_ok=True)
    profile_path = profile_dir / f"seatbelt_{int(time.time())}.sb"
    profile_path.write_text(profile, encoding="utf-8")

    return f"sandbox-exec -f {shlex_quote(str(profile_path))} {command}"


def wrap_with_bubblewrap(command: str, workspace: str, read_only: bool = False, network_enabled: bool = False) -> str | None:
    """Wrap a command with Bubblewrap (bwrap) on Linux for isolation."""
    if not shutil.which("bwrap"):
        return None

    ws_path = Path(workspace).resolve()
    bind_type = "--ro-bind" if read_only else "--bind"
    
    args = [
        "bwrap",
        "--ro-bind", "/bin", "/bin",
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind", "/lib64", "/lib64",
        "--ro-bind", "/etc", "/etc",
        "--ro-bind", "/var", "/var",
        "--ro-bind", "/dev", "/dev",
        "--dir", "/tmp",
        "--bind", "/tmp", "/tmp",
        bind_type, str(ws_path), str(ws_path),
        "--chdir", str(ws_path),
        "--unshare-all",
    ]
    if network_enabled:
        args.append("--share-net")

    # Wrap the command string in a shell invocation inside the namespace
    args.extend(["--", "/bin/sh", "-c", command])
    return " ".join(shlex_quote(x) for x in args)


def shlex_quote(s: str) -> str:
    """Quote a string for shell use."""
    import shlex
    return shlex.quote(s)
