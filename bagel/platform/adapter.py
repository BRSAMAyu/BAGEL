from __future__ import annotations

import locale
import os
import platform as _platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from bagel.schemas.base import StrictBaseModel


PlatformFamily = Literal["windows", "darwin", "linux", "unknown"]


def _has_windows_job_objects() -> bool:
    if _platform.system() != "Windows":
        return False
    try:
        import ctypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        return hasattr(advapi32, "CreateRestrictedToken") and hasattr(kernel32, "CreateJobObjectW")
    except Exception:
        return False


def _supports_posix_resource_limits() -> bool:
    try:
        import resource  # noqa: F401
    except Exception:
        return False
    return True


def _detect_platform_family(system: str) -> PlatformFamily:
    if system == "Windows":
        return "windows"
    if system == "Darwin":
        return "darwin"
    if system == "Linux":
        return "linux"
    return "unknown"


def _detect_default_shell() -> str:
    if _platform.system() == "Windows":
        for candidate in ("pwsh", "powershell", "cmd"):
            if shutil.which(candidate):
                return candidate
        return "cmd"
    shell = os.environ.get("SHELL", "").strip()
    if shell:
        return shell
    return "sh"


def _detect_utf8_console_support() -> bool:
    preferred = locale.getpreferredencoding(False).lower()
    if preferred == "utf-8":
        return True
    if bool(getattr(sys.flags, "utf8_mode", 0)):
        return True
    return os.environ.get("PYTHONUTF8") == "1"


class PlatformInfo(StrictBaseModel):
    family: PlatformFamily
    system: str
    release: str
    version: str
    machine: str
    python_version: str
    default_shell: str
    path_separator: str
    env_path_separator: str
    filesystem_encoding: str
    preferred_encoding: str = "utf-8"
    supports_process_groups: bool
    supports_process_tree_termination: bool
    supports_posix_resource_limits: bool
    supports_windows_job_objects: bool
    supports_utf8_console: bool
    supports_cmd: bool
    supports_powershell: bool
    supports_pwsh: bool

    def as_provenance(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "system": self.system,
            "release": self.release,
            "machine": self.machine,
            "default_shell": self.default_shell,
            "filesystem_encoding": self.filesystem_encoding,
            "preferred_encoding": self.preferred_encoding,
            "supports_process_tree_termination": self.supports_process_tree_termination,
            "supports_utf8_console": self.supports_utf8_console,
        }


def collect_platform_info() -> PlatformInfo:
    system = _platform.system()
    family = _detect_platform_family(system)
    supports_job_objects = _has_windows_job_objects()
    supports_process_groups = hasattr(os, "setsid")
    supports_tree_termination = (
        supports_job_objects
        if family == "windows"
        else hasattr(os, "killpg") and hasattr(os, "setsid")
    )
    default_shell = _detect_default_shell()
    return PlatformInfo(
        family=family,
        system=system,
        release=_platform.release(),
        version=_platform.version(),
        machine=_platform.machine(),
        python_version=_platform.python_version(),
        default_shell=default_shell,
        path_separator=os.sep,
        env_path_separator=os.pathsep,
        filesystem_encoding=sys.getfilesystemencoding() or "utf-8",
        supports_process_groups=supports_process_groups,
        supports_process_tree_termination=supports_tree_termination,
        supports_posix_resource_limits=_supports_posix_resource_limits(),
        supports_windows_job_objects=supports_job_objects,
        supports_utf8_console=_detect_utf8_console_support(),
        supports_cmd=bool(shutil.which("cmd")),
        supports_powershell=bool(shutil.which("powershell")),
        supports_pwsh=bool(shutil.which("pwsh")),
    )


class PlatformAdapter:
    """Unified adapter for shell, path, and process-tree semantics."""

    def __init__(self, info: PlatformInfo | None = None) -> None:
        self.info = info or collect_platform_info()

    @property
    def is_windows(self) -> bool:
        return self.info.family == "windows"

    def split_command(self, command: str) -> list[str]:
        try:
            return shlex.split(command, posix=not self.is_windows)
        except ValueError:
            if self.is_windows:
                return command.split()
            raise

    def normalize_executable(self, token: str) -> str:
        cleaned = token.strip().strip("\"'")
        return Path(cleaned.replace("\\", "/")).name.lower()

    def normalize_path(self, value: str) -> str:
        if self.is_windows:
            return value.replace("/", "\\")
        return value.replace("\\", "/")

    def quote_arg(self, value: str) -> str:
        if self.is_windows:
            return subprocess.list2cmdline([self.normalize_path(value)])
        return shlex.quote(value)

    def wrap_opaque_command(self, command: str) -> str:
        if self.is_windows:
            return f"cmd /c {subprocess.list2cmdline([command])}"
        return f"bash -c {shlex.quote(command)}"

    def terminate_process_tree(self, process: subprocess.Popen[Any], *, force: bool = False) -> None:
        if self.is_windows:
            process.kill() if force else process.terminate()
            return
        import signal

        sig = signal.SIGKILL if force else signal.SIGTERM
        if hasattr(os, "killpg"):
            os.killpg(process.pid, sig)
            return
        process.kill() if force else process.terminate()


def get_platform_adapter() -> PlatformAdapter:
    return PlatformAdapter()

