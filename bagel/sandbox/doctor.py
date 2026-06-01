"""Sandbox diagnostic — outputs platform capability matrix.

Usage:
    python -m bagel.sandbox.doctor
    # or from CLI: bagel sandbox doctor
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from bagel.platform import collect_platform_info


@dataclass
class SandboxCapability:
    name: str
    available: bool
    details: str = ""


def check_platform() -> dict[str, str]:
    pinfo = collect_platform_info()
    return {
        "system": pinfo.system,
        "release": pinfo.release,
        "machine": pinfo.machine,
        "python": pinfo.python_version,
        "shell": pinfo.default_shell,
        "encoding": pinfo.filesystem_encoding,
    }


def check_seatbelt() -> SandboxCapability:
    """Check macOS Seatbelt (sandbox-exec) availability."""
    if platform.system() != "Darwin":
        return SandboxCapability("seatbelt", False, "Only available on macOS")

    sandbox_exec = shutil.which("sandbox-exec")
    if not sandbox_exec:
        return SandboxCapability("seatbelt", False, "sandbox-exec not found in PATH")

    # Try a simple Seatbelt profile
    try:
        result = subprocess.run(
            [sandbox_exec, "-p", "(version 1)(deny default)", "echo", "ok"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0 and "ok" in result.stdout:
            return SandboxCapability("seatbelt", True, f"Available at {sandbox_exec}")
        # Exit code 71 = EPERM from SIP, but sandbox-exec is still usable by BAGEL subprocess
        if result.returncode == 71:
            return SandboxCapability("seatbelt", True, f"Available at {sandbox_exec} (SIP restricts terminal test)")
        return SandboxCapability("seatbelt", False, f"sandbox-exec returned {result.returncode}")
    except Exception as e:
        return SandboxCapability("seatbelt", False, f"Error: {e}")


def check_docker() -> SandboxCapability:
    """Check Docker availability and version."""
    docker = shutil.which("docker")
    if not docker:
        return SandboxCapability("docker", False, "docker not found in PATH")

    try:
        result = subprocess.run(
            [docker, "version", "--format", "{{.Server.Version}}"],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            version = result.stdout.strip()
            # Check if Docker daemon is running
            info = subprocess.run(
                [docker, "info", "--format", "{{.ServerVersion}}"],
                capture_output=True, text=True, timeout=10,
            )
            if info.returncode == 0:
                return SandboxCapability("docker", True, f"Docker {version} (daemon running)")
            return SandboxCapability("docker", False, f"Docker {version} installed but daemon not running")
        return SandboxCapability("docker", False, "docker version returned empty")
    except FileNotFoundError:
        return SandboxCapability("docker", False, "docker not found")
    except subprocess.TimeoutExpired:
        return SandboxCapability("docker", False, "docker command timed out (daemon may not be running)")
    except Exception as e:
        return SandboxCapability("docker", False, f"Error: {e}")


def check_bubblewrap() -> SandboxCapability:
    """Check Linux bubblewrap (bwrap) availability."""
    if platform.system() != "Linux":
        return SandboxCapability("bwrap", False, "Only available on Linux")

    bwrap = shutil.which("bwrap")
    if not bwrap:
        return SandboxCapability("bwrap", False, "bwrap not found in PATH")

    try:
        result = subprocess.run(
            [bwrap, "--version"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            return SandboxCapability("bwrap", True, f"Available: {version}")
        return SandboxCapability("bwrap", False, f"bwrap returned {result.returncode}")
    except Exception as e:
        return SandboxCapability("bwrap", False, f"Error: {e}")


def check_landlock() -> SandboxCapability:
    """Check Linux Landlock (kernel 5.13+) availability."""
    if platform.system() != "Linux":
        return SandboxCapability("landlock", False, "Only available on Linux")

    # Check kernel version
    try:
        release = platform.release()
        parts = release.split(".")
        major, minor = int(parts[0]), int(parts[1].split("-")[0])
        if major > 5 or (major == 5 and minor >= 13):
            return SandboxCapability("landlock", True, f"Kernel {release} (>= 5.13)")
        return SandboxCapability("landlock", False, f"Kernel {release} (< 5.13)")
    except Exception as e:
        return SandboxCapability("landlock", False, f"Error: {e}")


def check_windows_shells() -> SandboxCapability:
    """Check native Windows command shells used by BAGEL."""
    if platform.system() != "Windows":
        return SandboxCapability("windows_shells", False, "Only relevant on Windows")

    shells = []
    for name in ("pwsh", "powershell", "cmd"):
        path = shutil.which(name)
        if path:
            shells.append(f"{name}={path}")

    if shells:
        return SandboxCapability("windows_shells", True, "; ".join(shells))
    return SandboxCapability("windows_shells", False, "cmd/powershell/pwsh not found in PATH")


def check_windows_utf8_console() -> SandboxCapability:
    """Check UTF-8 console capability on Windows."""
    if platform.system() != "Windows":
        return SandboxCapability("windows_utf8_console", False, "Only relevant on Windows")
    info = collect_platform_info()
    if info.supports_utf8_console:
        return SandboxCapability("windows_utf8_console", True, "UTF-8 console mode available")
    return SandboxCapability(
        "windows_utf8_console",
        False,
        "UTF-8 console mode not detected (set PYTHONUTF8=1 or use UTF-8 code page)",
    )


def check_windows_restricted_token() -> SandboxCapability:
    """Check whether native Windows process sandbox primitives can be reached.

    This is intentionally conservative. BAGEL can already run commands with
    subprocess timeouts on Windows, but Restricted Token / Job Object execution
    is the target for production-grade native containment.
    """
    if platform.system() != "Windows":
        return SandboxCapability("windows_restricted_token", False, "Only available on Windows")

    try:
        import ctypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        has_restricted_token = hasattr(advapi32, "CreateRestrictedToken")
        has_job_object = hasattr(kernel32, "CreateJobObjectW")
        if has_restricted_token and has_job_object:
            return SandboxCapability(
                "windows_restricted_token",
                True,
                "CreateRestrictedToken and Job Objects are available",
            )
        missing = []
        if not has_restricted_token:
            missing.append("CreateRestrictedToken")
        if not has_job_object:
            missing.append("CreateJobObjectW")
        return SandboxCapability("windows_restricted_token", False, f"Missing: {', '.join(missing)}")
    except Exception as e:
        return SandboxCapability("windows_restricted_token", False, f"Error: {e}")


def check_windows_long_paths() -> SandboxCapability:
    """Report whether Windows long path support appears enabled."""
    if platform.system() != "Windows":
        return SandboxCapability("windows_long_paths", False, "Only relevant on Windows")

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
        if int(value) == 1:
            return SandboxCapability("windows_long_paths", True, "LongPathsEnabled=1")
        return SandboxCapability("windows_long_paths", False, "LongPathsEnabled=0")
    except Exception as e:
        return SandboxCapability("windows_long_paths", False, f"Unable to read registry: {e}")


def check_network_isolation() -> SandboxCapability:
    """Check network isolation capabilities."""
    caps = []
    if platform.system() == "Darwin":
        sb = check_seatbelt()
        if sb.available:
            caps.append("seatbelt network policy")
    if platform.system() == "Linux":
        if check_bubblewrap().available:
            caps.append("bwrap --unshare-net")
    if platform.system() == "Windows":
        rt = check_windows_restricted_token()
        if rt.available:
            caps.append("restricted token process policy")

    # Check if we can set proxy env vars (always available)
    caps.append("proxy env vars")

    # Check if sitecustomize.py injection works
    try:
        import site
        site_packages = site.getsitepackages()
        if site_packages:
            caps.append("sitecustomize.py injection")
    except Exception:
        pass

    return SandboxCapability(
        "network_isolation",
        bool(caps),
        "; ".join(caps) if caps else "No network isolation methods available",
    )


def check_resource_limits() -> SandboxCapability:
    """Check resource limit capabilities."""
    caps = []
    try:
        import resource
        # Check if we can set RLIMIT_CPU
        resource.getrlimit(resource.RLIMIT_CPU)
        caps.append("RLIMIT_CPU (CPU time)")
    except (ImportError, AttributeError, OSError):
        pass

    try:
        import resource
        resource.getrlimit(resource.RLIMIT_AS)
        caps.append("RLIMIT_AS (memory)")
    except (ImportError, AttributeError, OSError):
        pass

    if platform.system() == "Darwin":
        caps.append("signal.alarm (wall-clock timeout)")
    if platform.system() == "Windows":
        caps.append("subprocess timeout")
        if check_windows_restricted_token().available:
            caps.append("Job Object limits")

    return SandboxCapability(
        "resource_limits",
        bool(caps),
        "; ".join(caps) if caps else "No resource limit methods available",
    )


def check_git() -> SandboxCapability:
    """Check git availability."""
    git = shutil.which("git")
    if not git:
        return SandboxCapability("git", False, "git not found in PATH")

    try:
        result = subprocess.run(
            [git, "--version"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            version = result.stdout.strip()
            return SandboxCapability("git", True, version)
        return SandboxCapability("git", False, f"git returned {result.returncode}")
    except Exception as e:
        return SandboxCapability("git", False, f"Error: {e}")


def run_diagnostics() -> list[SandboxCapability]:
    """Run all sandbox diagnostics and return results."""
    return [
        check_seatbelt(),
        check_docker(),
        check_bubblewrap(),
        check_landlock(),
        check_windows_shells(),
        check_windows_utf8_console(),
        check_windows_restricted_token(),
        check_windows_long_paths(),
        check_network_isolation(),
        check_resource_limits(),
        check_git(),
    ]


def format_report(platform_info: dict[str, str], capabilities: list[SandboxCapability]) -> str:
    """Format the diagnostic report."""
    lines = []
    lines.append("=== BAGEL Sandbox Doctor ===")
    lines.append("")
    lines.append("Platform:")
    for k, v in platform_info.items():
        lines.append(f"  {k}: {v}")
    lines.append("")
    lines.append("Capabilities:")

    status_map = {True: "OK", False: "MISSING"}
    for cap in capabilities:
        status = status_map[cap.available]
        detail = f" — {cap.details}" if cap.details else ""
        lines.append(f"  [{status:>7}] {cap.name}{detail}")

    lines.append("")
    lines.append("Recommendations:")

    recs = []
    has_docker = any(c.name == "docker" and c.available for c in capabilities)
    has_seatbelt = any(c.name == "seatbelt" and c.available for c in capabilities)
    has_bwrap = any(c.name == "bwrap" and c.available for c in capabilities)
    has_windows_restricted = any(c.name == "windows_restricted_token" and c.available for c in capabilities)
    has_windows_shells = any(c.name == "windows_shells" and c.available for c in capabilities)

    if platform.system() == "Darwin" and not has_seatbelt:
        recs.append("  macOS Seatbelt not available — install Xcode Command Line Tools")
    if platform.system() == "Linux" and not has_bwrap:
        recs.append("  bubblewrap not installed — install 'bubblewrap' package for sandboxing")
    if platform.system() == "Windows" and not has_windows_shells:
        recs.append("  Windows shell support missing — ensure cmd.exe or PowerShell is available in PATH")
    if platform.system() == "Windows" and not has_windows_restricted:
        recs.append("  Windows native sandbox hardening incomplete — use Docker Desktop for strong isolation until Restricted Token support is enabled")
    if not has_docker:
        recs.append("  Docker not available — install Docker for container-based sandboxing")
    if has_docker:
        recs.append("  Docker available — SWE-bench and container benchmarks will work")
    if has_seatbelt or has_bwrap:
        recs.append("  Platform sandboxing available — local sandbox mode will use it")
    if has_windows_restricted:
        recs.append("  Windows native sandbox primitives available — enable Restricted Token/Job Object runner")

    if not recs:
        recs.append("  All checks passed — sandbox is fully operational")

    for rec in recs:
        lines.append(rec)

    return "\n".join(lines)


def main() -> None:
    platform_info = check_platform()
    capabilities = run_diagnostics()
    report = format_report(platform_info, capabilities)
    print(report)


if __name__ == "__main__":
    main()
