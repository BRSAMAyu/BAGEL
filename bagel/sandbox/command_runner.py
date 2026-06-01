from __future__ import annotations

import hashlib
import os
import platform
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Literal

try:  # pragma: no cover - exercised on non-POSIX platforms in downstream CI.
    import resource as _resource_mod
except ImportError:  # Windows does not provide the POSIX resource module.
    _resource_mod = None

from pydantic import Field

from bagel.platform import build_sandbox_provenance, get_platform_adapter
from bagel.schemas.base import StrictBaseModel, new_id
from bagel.schemas.feedback import FeedbackNode

# ---------------------------------------------------------------------------
# Network-isolation environment variables
# ---------------------------------------------------------------------------

NETWORK_BLOCKED_ENV: dict[str, str] = {
    "http_proxy": "127.0.0.1:1",
    "https_proxy": "127.0.0.1:1",
    "HTTP_PROXY": "127.0.0.1:1",
    "HTTPS_PROXY": "127.0.0.1:1",
    "NO_PROXY": "",
    "no_proxy": "",
}

# ---------------------------------------------------------------------------
# Signal quality labels
# ---------------------------------------------------------------------------

SignalQuality = Literal[
    "valid_signal",
    "noisy_signal",
    "environment_error",
    "insufficient_signal",
]

# Regex patterns for signal quality classification
_ASSERTION_PATTERNS = re.compile(
    r"AssertionError|Assertion failed|assert\s+\w+",
    re.IGNORECASE,
)
_SYNTAX_ERROR_PATTERNS = re.compile(
    r"SyntaxError|IndentationError|TabError",
)
_IMPORT_ERROR_PATTERNS = re.compile(
    r"ImportError|ModuleNotFoundError|dependency|No module named",
    re.IGNORECASE,
)
_SETUP_ERROR_PATTERNS = re.compile(
    r"error:\s*setup|error:\s*install|pip install|could not find|not found",
    re.IGNORECASE,
)
_FLAKY_PATTERNS = re.compile(
    r"resource temporarily unavailable|connection refused|connection reset|"
    r"random seed|flaky|race condition|deadlock|EADDRINUSE|ECONNREFUSED|"
    r"timeout.*retry|retry.*timeout",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Environment hash filenames
# ---------------------------------------------------------------------------

_ENV_HASH_FILENAMES = (
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "Pipfile",
    "Pipfile.lock",
    "poetry.lock",
    "uv.lock",
    "tox.ini",
    ".python-version",
)


class ShellCommandTranslator:
    """Translates POSIX shell commands to Windows native equivalents where needed."""

    @staticmethod
    def translate(command: str, platform_adapter: Any | None = None) -> str:
        if platform_adapter is None:
            is_windows = platform.system() == "Windows"
            adapter = None
        else:
            is_windows = bool(getattr(platform_adapter, "is_windows", False))
            adapter = platform_adapter
        if not is_windows:
            return command

        try:
            parts = shlex.split(command, posix=False)
        except Exception:
            try:
                parts = shlex.split(command, posix=True)
            except Exception:
                parts = command.split()

        if not parts:
            return command

        first = parts[0]
        
        def quote(val: str) -> str:
            if adapter is not None:
                val = adapter.normalize_path(val)
            else:
                val = val.replace("/", "\\")
            if val.startswith('"') and val.endswith('"'):
                return val
            return subprocess.list2cmdline([val])

        # Translate file copying
        if first == "cp":
            args = [p for p in parts[1:] if not p.startswith("-")]
            if len(args) >= 2:
                src, dest = args[0], args[1]
                if "-r" in parts[1:] or "-R" in parts[1:]:
                    return f"xcopy /E /I /Y {quote(src)} {quote(dest)}"
                else:
                    return f"copy /Y {quote(src)} {quote(dest)}"

        # Translate file moving
        if first == "mv":
            args = [p for p in parts[1:] if not p.startswith("-")]
            if len(args) >= 2:
                return f"move /Y {quote(args[0])} {quote(args[1])}"

        # Translate folder creation
        if first == "mkdir":
            args = [p for p in parts[1:] if p != "-p" and not p.startswith("-")]
            if args:
                return f"mkdir {quote(args[0])}"

        # Translate touch
        if first == "touch":
            args = [p for p in parts[1:] if not p.startswith("-")]
            if args:
                return f"type nul > {quote(args[0])}"

        return command


class CommandResult(StrictBaseModel):
    """Result of a sandboxed command execution."""

    command: str
    cwd: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False
    log_path: str | None = None
    environment_hash: str | None = None
    artifact_snapshot: str | None = None
    provenance: dict[str, Any] = Field(default_factory=dict)


class ResourceLimits(StrictBaseModel):
    """Optional CPU / memory resource limits for sandboxed commands."""

    cpu_seconds: int = 120
    memory_mb: int = 2048


class LocalSandbox:
    """Local sandbox with command validation, resource limits, and isolation."""

    # Destructive command blocklist -- always enforced.
    blocked_tokens: frozenset[str] = frozenset(
        {
            "rm",
            "shutdown",
            "shutdown.exe",
            "reboot",
            "mkfs",
            "dd",
            "curl",
            "curl.exe",
            "wget",
            "wget.exe",
            "ssh",
            "ssh.exe",
            "scp",
            "scp.exe",
            # Windows destructive/admin shells.
            "del",
            "erase",
            "rd",
            "rmdir",
            "format",
            "format.com",
            "diskpart",
            "diskpart.exe",
            "reg",
            "reg.exe",
            "regedit",
            "regedit.exe",
            "takeown",
            "takeown.exe",
            "icacls",
            "icacls.exe",
            "net",
            "net.exe",
            "netsh",
            "netsh.exe",
        }
    )

    # Default allowed executables (used in blocklist mode and as baseline).
    allowed_executables: frozenset[str] = frozenset(
        {
            "python",
            "python.exe",
            "python3",
            "python3.exe",
            "py",
            "py.exe",
            "pytest",
            "pytest.exe",
            "git",
            "git.exe",
            "uv",
            "uv.exe",
            "bash",
            "sh",
            "cmd",
            "cmd.exe",
            "powershell",
            "powershell.exe",
            "pwsh",
            "pwsh.exe",
            "docker",
            "docker.exe",
            # Windows shell built-ins / standard utilities emitted by
            # ShellCommandTranslator.
            "copy",
            "xcopy",
            "xcopy.exe",
            "move",
            "mkdir",
            "type",
        }
    )

    def __init__(
        self,
        *,
        whitelist_mode: bool = False,
        command_whitelist: set[str] | None = None,
        permission_profile: str = "workspace_write",
        required_backend: str | None = None,
        fail_closed_backend: bool = False,
        on_event: Callable[[Any], None] | None = None,
        platform_adapter: Any | None = None,
    ) -> None:
        """Initialise the sandbox.

        Parameters
        ----------
        whitelist_mode:
            When *True*, only commands whose executable appears in
            *command_whitelist* are allowed.  When *False* (the default) the
            blocklist is used to reject commands containing *blocked_tokens* and
            the executable must still be in *allowed_executables*.
        command_whitelist:
            Explicit set of allowed executables for whitelist mode.  If not
            provided when *whitelist_mode* is *True*, falls back to
            *allowed_executables*.
        """
        self.whitelist_mode = whitelist_mode
        self.command_whitelist = frozenset(
            command_whitelist if command_whitelist is not None else self.allowed_executables
        )
        self.active_processes: set[subprocess.Popen] = set()
        self.permission_profile = permission_profile
        self.required_backend = required_backend
        self.fail_closed_backend = fail_closed_backend
        self._on_event = on_event
        self._platform_adapter = platform_adapter or get_platform_adapter()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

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
        """Execute *command* inside the sandbox.

        Parameters
        ----------
        command:
            Shell command string.
        cwd:
            Working directory for execution.
        timeout:
            Wall-clock timeout in seconds.
        logs_dir:
            Optional directory for log persistence.
        env_overrides:
            Extra environment variables merged on top of the isolated env.
        network_enabled:
            When *False* (default) network-blocking env vars are injected.
        resource_limits:
            Optional CPU / memory limits (POSIX only, skipped on Darwin).
        """
        translated = ShellCommandTranslator.translate(command, platform_adapter=self._platform_adapter)
        self._validate_command(translated, cwd=cwd)

        # Resolve host sandbox backend with optional fail-closed enforcement.
        from bagel.sandbox.lifecycle import (
            resolve_local_sandbox_backend,
            wrap_with_bubblewrap,
            wrap_with_seatbelt,
        )

        sandbox_type, backend_available, backend_reason = resolve_local_sandbox_backend(
            required_backend=self.required_backend,
            fail_closed=self.fail_closed_backend,
        )
        if sandbox_type == "seatbelt":
            wrapped = wrap_with_seatbelt(translated, str(cwd), read_only=False)
            if wrapped:
                translated = wrapped
        elif sandbox_type == "bubblewrap":
            wrapped = wrap_with_bubblewrap(translated, str(cwd), read_only=False, network_enabled=network_enabled)
            if wrapped:
                translated = wrapped

        started = time.time()
        env = self._isolated_env(cwd, network=network_enabled)
        env.setdefault("PYTHONPATH", str(cwd))
        if env_overrides:
            env.update(env_overrides)

        env_hash = self.compute_env_hash(cwd)

        # Resource limits: POSIX setrlimit on Linux, wall-clock alarm fallback
        # on macOS. Windows uses subprocess wall-clock timeout only for now.
        preexec = None
        if resource_limits:
            if _resource_mod is not None and hasattr(os, "fork") and platform.system() != "Darwin":
                preexec = self._set_resource_limits(
                    resource_limits.cpu_seconds,
                    resource_limits.memory_mb,
                )
            elif platform.system() == "Darwin" and resource_limits.cpu_seconds > 0:
                preexec = self._set_darwin_alarm(resource_limits.cpu_seconds)

        # Define combined preexec function to support setsid and limits
        def preexec_fn_combined():
            if hasattr(os, "setsid"):
                os.setsid()
            if preexec:
                preexec()

        try:
            p = subprocess.Popen(
                translated,
                cwd=cwd,
                shell=True,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                preexec_fn=preexec_fn_combined if hasattr(os, "setsid") or preexec else None,
            )
            self.active_processes.add(p)
            if platform.system() == "Windows":
                try:
                    self._assign_to_windows_job_object(p, resource_limits)
                except Exception as ex:
                    import logging
                    logging.getLogger(__name__).warning("Failed to assign process to Windows Job Object: %s", ex)
            stdout, stderr = p.communicate(timeout=timeout)
            timed_out = False
            exit_code = p.returncode
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = 124
            # Double-barrier termination
            import signal
            if hasattr(os, "killpg") and hasattr(os, "setsid"):
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                # Wait up to 2.0s
                shutdown_start = time.time()
                while time.time() - shutdown_start < 2.0:
                    if p.poll() is not None:
                        break
                    time.sleep(0.1)
                if p.poll() is None:
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            else:
                p.terminate()
                time.sleep(0.5)
                if p.poll() is None:
                    p.kill()
            # Clean up streams
            try:
                stdout, stderr = p.communicate(timeout=1.0)
            except Exception:
                stdout, stderr = "", "command timed out"
        finally:
            if 'p' in locals():
                self.active_processes.discard(p)

        duration_ms = int((time.time() - started) * 1000)
        artifact_snapshot = self._snapshot_artifacts(cwd, logs_dir) if logs_dir else None

        from bagel.security.secret_redaction import redact_secrets
        redacted_stdout = redact_secrets(stdout)
        redacted_stderr = redact_secrets(stderr)

        fallback_backend = (
            self.required_backend
            if self.required_backend and self.required_backend != sandbox_type
            else None
        )
        terminal_reason = (
            "timeout" if timed_out else "completed" if exit_code == 0 else "nonzero_exit"
        )
        if backend_reason and fallback_backend:
            terminal_reason = "backend_unavailable_fallback"

        provenance = build_sandbox_provenance(
            backend=sandbox_type,
            permission_profile=self.permission_profile,
            network_enabled=network_enabled,
            terminal_reason=terminal_reason,
            platform_info=self._platform_adapter.info.as_provenance(),
            backend_available=backend_available,
            backend_reason=backend_reason,
            fallback_backend=fallback_backend,
        )

        result = CommandResult(
            command=command,
            cwd=str(cwd),
            exit_code=exit_code,
            stdout=redacted_stdout,
            stderr=redacted_stderr,
            duration_ms=duration_ms,
            timed_out=timed_out,
            environment_hash=env_hash,
            artifact_snapshot=artifact_snapshot,
            provenance=provenance,
        )

        if logs_dir:
            logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = logs_dir / f"{new_id('cmd')}.log"
            log_path.write_text(
                f"$ {command}\n\nSTDOUT:\n{redacted_stdout}\n\nSTDERR:\n{redacted_stderr}\n",
                encoding="utf-8",
            )
            result = result.model_copy(update={"log_path": str(log_path)})

        self._emit_event(
            {
                "type": "CommandFinished",
                "backend": sandbox_type,
                "exit_code": exit_code,
                "timed_out": timed_out,
                "provenance": provenance,
            }
        )
        return result

    def apply_patch(
        self,
        patch: str,
        workspace: Path,
        logs_dir: Path | None = None,
    ) -> CommandResult:
        """Apply a patch to *workspace*. Extracts diffs from LLM output automatically.

        Handles: pure unified diffs, markdown-wrapped diffs, JSON with patch fields,
        and str_replace-style edits as a fallback.
        """
        from bagel.sandbox.patch_utils import extract_patch, apply_str_replace_edits, normalize_patch_paths

        extracted = extract_patch(patch)
        clean_patch = extracted.patch

        if not clean_patch:
            return CommandResult(
                command="git apply",
                cwd=str(workspace),
                exit_code=1, stdout="", stderr="Patch is empty after extraction",
                timed_out=False, log_path=None, duration_ms=0,
            )

        clean_patch = normalize_patch_paths(clean_patch, workspace)
        self._validate_patch(clean_patch)

        # If extraction produced str_replace edits, apply those instead
        if extracted.method == "str_replace":
            success, result_text = apply_str_replace_edits(clean_patch, workspace)
            if success:
                return CommandResult(
                    command="str_replace",
                    cwd=str(workspace),
                    exit_code=0, stdout=result_text, stderr="",
                    timed_out=False, log_path=None, duration_ms=0,
                )
            return CommandResult(
                command="str_replace",
                cwd=str(workspace),
                exit_code=1, stdout="", stderr=f"str_replace failed: {result_text}",
                timed_out=False, log_path=None, duration_ms=0,
            )

        # Standard unified diff application
        if not clean_patch.endswith("\n"):
            clean_patch += "\n"
        patch_file = (logs_dir or workspace) / f"{new_id('patch')}.diff"
        patch_file.parent.mkdir(parents=True, exist_ok=True)
        patch_file.write_text(clean_patch, encoding="utf-8")

        result = self.run_command(
            f"git apply --whitespace=nowarn {self._quote_shell_arg(str(patch_file.resolve()))}",
            workspace,
            timeout=30,
            logs_dir=logs_dir,
        )

        if result.exit_code == 0:
            return result
        if self._patch_reverse_check(clean_patch, workspace, logs_dir):
            return result.model_copy(update={
                "exit_code": 0,
                "stdout": (result.stdout + "\nPatch already present in workspace.").strip(),
                "stderr": "",
            })

        # Retry with --3way for better conflict resolution
        result3 = self.run_command(
            f"git apply --3way --whitespace=nowarn {self._quote_shell_arg(str(patch_file.resolve()))}",
            workspace,
            timeout=30,
            logs_dir=logs_dir,
        )
        if result3.exit_code == 0:
            return result3
        if self._patch_reverse_check(clean_patch, workspace, logs_dir):
            return result3.model_copy(update={
                "exit_code": 0,
                "stdout": (result3.stdout + "\nPatch already present in workspace.").strip(),
                "stderr": "",
            })

        # Last resort: apply each file's diff independently
        from bagel.sandbox.patch_utils import split_diff_by_file
        file_diffs = split_diff_by_file(clean_patch)
        if len(file_diffs) > 1:
            applied_any = False
            last_error = ""
            for single_diff in file_diffs:
                single_file = (logs_dir or workspace) / f"{new_id('patch')}.diff"
                single_file.write_text(single_diff, encoding="utf-8")
                r = self.run_command(
                    f"git apply --whitespace=nowarn {self._quote_shell_arg(str(single_file.resolve()))}",
                    workspace, timeout=30, logs_dir=logs_dir,
                )
                if r.exit_code == 0:
                    applied_any = True
                else:
                    last_error = r.stderr
            if applied_any:
                return CommandResult(
                    command="git apply partial",
                    cwd=str(workspace),
                    exit_code=0, stdout="Applied partial patch (some hunks)",
                    stderr="", timed_out=False, log_path=None, duration_ms=0,
                )
            return CommandResult(
                command="git apply partial",
                cwd=str(workspace),
                exit_code=1, stdout="", stderr=f"All file-level patches failed: {last_error[:500]}",
                timed_out=False, log_path=None, duration_ms=0,
            )

        return result

    def _patch_reverse_check(self, patch: str, workspace: Path, logs_dir: Path | None = None) -> bool:
        """Return true when *patch* is already represented in the worktree."""
        if not patch.strip():
            return False
        patch_file = (logs_dir or workspace) / f"{new_id('patch')}.diff"
        patch_file.parent.mkdir(parents=True, exist_ok=True)
        patch_file.write_text(patch if patch.endswith("\n") else patch + "\n", encoding="utf-8")
        result = self.run_command(
            f"git apply --reverse --check {self._quote_shell_arg(str(patch_file.resolve()))}",
            workspace,
            timeout=30,
            logs_dir=logs_dir,
        )
        return result.exit_code == 0

    def run_tests(
        self,
        test_command: str,
        workspace: Path,
        logs_dir: Path,
        related_actions: list[str] | None = None,
        timeout: int = 60,
        *,
        network_enabled: bool = False,
        resource_limits: ResourceLimits | None = None,
    ) -> FeedbackNode:
        """Run *test_command* and return a :class:`FeedbackNode`.

        Test commands from benchmark suites (SWE-bench, etc.) may use
        non-standard executables (e.g. ``test_foo (module.TestCase)``) that
        are not in :attr:`allowed_executables`.  We wrap such commands in
        ``bash -c`` so they are always executable.
        """
        # Wrap test commands that do not start with an allowed executable.
        # SWE-bench tasks use various test command formats:
        #   Django: "test_foo (module.tests.TestClass)"
        #   SymPy: "test_issue_1234"  (py.test style)
        #   requests: "test_foo.py::TestClass::test_method"
        #   scikit-learn: "path/to/test_file.py::test_method"
        # These need to be wrapped in a way that bash can execute them.
        parts = self._split_command(test_command)
        if parts:
            first_exec = self._executable_name(parts[0])
            if first_exec not in self.allowed_executables:
                # Heuristic: if it looks like a pytest-style path (contains ::),
                # wrap with python -m pytest.
                if "::" in test_command or test_command.endswith(".py"):
                    test_command = f"python -m pytest -x {test_command}"
                else:
                    # For Django-style or SymPy-style test identifiers,
                    # just try to run them as-is via bash -c.
                    # These will likely fail with "command not found" or
                    # "syntax error", which is caught as a test failure.
                    # This is acceptable: the task simply reports test failure.
                    test_command = self._wrap_shell_command(test_command)

        result = self.run_command(
            test_command,
            workspace,
            timeout=timeout,
            logs_dir=logs_dir,
            network_enabled=network_enabled,
            resource_limits=resource_limits,
        )
        source = (
            "pytest"
            if "pytest" in test_command
            else "unittest"
            if "unittest" in test_command
            else "custom_test"
        )

        quality = self.label_signal_quality(result, test_command)

        if result.timed_out:
            status = "timeout"
        elif result.exit_code == 0:
            status = "passed"
        else:
            status = "failed"

        summary = self._summarize(result)
        return FeedbackNode(
            source=source,
            result=status,
            raw_output_ref=result.log_path or "",
            signal_quality=quality,
            observed_summary=summary,
            related_actions=related_actions or [],
            exit_code=result.exit_code,
            duration_ms=result.duration_ms,
        )

    # ------------------------------------------------------------------
    # Signal quality labeling
    # ------------------------------------------------------------------

    def label_signal_quality(self, result: CommandResult, test_command: str) -> SignalQuality:
        """Classify the signal quality of a command result.

        Rules (applied in priority order):

        1. **exit_code == 0** -- ``valid_signal``
        2. **timed_out** -- ``noisy_signal``
        3. **assertion failure with stack trace** -- ``valid_signal``
        4. **syntax / import / dependency setup error** -- ``environment_error``
        5. **flaky indicators** -- ``noisy_signal``
        6. **insufficient output** (both stdout and stderr empty) -- ``insufficient_signal``
        7. Default -- ``valid_signal``
        """
        combined_output = f"{result.stdout}\n{result.stderr}"

        if result.exit_code == 0:
            return "valid_signal"

        if result.timed_out:
            return "noisy_signal"

        if _ASSERTION_PATTERNS.search(combined_output):
            return "valid_signal"

        if _SYNTAX_ERROR_PATTERNS.search(combined_output):
            return "environment_error"

        if _IMPORT_ERROR_PATTERNS.search(combined_output):
            return "environment_error"

        if _SETUP_ERROR_PATTERNS.search(combined_output):
            return "environment_error"

        if _FLAKY_PATTERNS.search(combined_output):
            return "noisy_signal"

        if not result.stdout.strip() and not result.stderr.strip():
            return "insufficient_signal"

        return "valid_signal"

    # ------------------------------------------------------------------
    # Workspace snapshots & environment hashing
    # ------------------------------------------------------------------

    def snapshot_workspace(self, workspace_path: Path, artifacts_dir: Path) -> str:
        """Snapshot workspace files and return a SHA-256 hash.

        The hash covers file paths, sizes, and modification times.  A record
        is appended to ``artifacts_dir / workspace_snapshots.jsonl``.
        """
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        for path in sorted(workspace_path.rglob("*")):
            if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                digest.update(str(path.relative_to(workspace_path)).encode("utf-8"))
                digest.update(str(stat.st_size).encode("utf-8"))
                digest.update(str(int(stat.st_mtime)).encode("utf-8"))
        snapshot = digest.hexdigest()
        snapshot_file = artifacts_dir / "workspace_snapshots.jsonl"
        with snapshot_file.open("a", encoding="utf-8") as handle:
            handle.write(snapshot + "\n")
        return snapshot

    def compute_env_hash(self, workspace_path: Path) -> str:
        """Compute a SHA-256 hash of environment- defining files.

        Includes ``requirements.txt``, ``pyproject.toml``, ``setup.py``, etc.
        Also incorporates platform and Python version so that cross-platform
        mismatches are detected.
        """
        digest = hashlib.sha256()
        digest.update(platform.platform().encode("utf-8"))
        digest.update(platform.python_version().encode("utf-8"))

        if workspace_path.exists():
            # Sort for deterministic ordering across runs.
            for name in sorted(
                p.name for p in workspace_path.iterdir() if p.is_file()
            )[:200]:
                digest.update(name.encode("utf-8"))

            for filename in _ENV_HASH_FILENAMES:
                target = workspace_path / filename
                if target.is_file():
                    try:
                        digest.update(filename.encode("utf-8"))
                        digest.update(target.read_bytes())
                    except OSError:
                        continue

        return digest.hexdigest()

    # ------------------------------------------------------------------
    # Environment isolation
    # ------------------------------------------------------------------

    def _isolated_env(self, cwd: Path, network: bool = False) -> dict[str, str]:
        """Build an isolated environment dict for shadow-worktree execution."""
        env = os.environ.copy()
        env["PYTHONPYCACHEPREFIX"] = str(cwd / ".pycache_isolated")
        env["PYTEST_CACHE_DIR"] = str(cwd / ".pytest_cache_isolated")
        env["PIP_CACHE_DIR"] = str(cwd / ".pip_cache_isolated")
        env["XDG_CACHE_HOME"] = str(cwd / ".cache_isolated")
        env["PYTEST_ADDOPTS"] = (
            f"{env.get('PYTEST_ADDOPTS', '')} -o cache_dir={cwd / '.pytest_cache_isolated'}"
        ).strip()
        if not network:
            env.update(NETWORK_BLOCKED_ENV)
            # Create a sandboxed socket connection interception folder
            containment_dir = cwd / ".sandbox_containment"
            containment_dir.mkdir(parents=True, exist_ok=True)
            sitecustomize_path = containment_dir / "sitecustomize.py"
            if not sitecustomize_path.exists():
                code = (
                    "import socket\n"
                    "import sys\n"
                    "\n"
                    "_orig_connect = socket.socket.connect\n"
                    "_orig_connect_ex = socket.socket.connect_ex\n"
                    "\n"
                    "def sandboxed_connect(self, address):\n"
                    "    host = address[0]\n"
                    "    if host not in ('localhost', '127.0.0.1', '::1'):\n"
                    "        raise socket.error(f'Network access blocked by sandbox containment: {address}')\n"
                    "    return _orig_connect(self, address)\n"
                    "\n"
                    "def sandboxed_connect_ex(self, address):\n"
                    "    host = address[0]\n"
                    "    if host not in ('localhost', '127.0.0.1', '::1'):\n"
                    "        import errno\n"
                    "        return errno.EACCES\n"
                    "    return _orig_connect_ex(self, address)\n"
                    "\n"
                    "socket.socket.connect = sandboxed_connect\n"
                    "socket.socket.connect_ex = sandboxed_connect_ex\n"
                )
                sitecustomize_path.write_text(code, encoding="utf-8")
            
            orig_pythonpath = env.get("PYTHONPATH", "")
            if orig_pythonpath:
                env["PYTHONPATH"] = f"{containment_dir}{os.pathsep}{orig_pythonpath}"
            else:
                env["PYTHONPATH"] = str(containment_dir)
        return env

    # Keep the old name as a backward-compatible alias.
    def isolated_env(self, cwd: Path) -> dict[str, str]:
        """Backward-compatible wrapper around :meth:`_isolated_env`."""
        return self._isolated_env(cwd, network=False)

    # ------------------------------------------------------------------
    # Resource limits (POSIX)
    # ------------------------------------------------------------------

    @staticmethod
    def _set_resource_limits(cpu_seconds: int, memory_mb: int):
        """Return a *preexec_fn* that sets ``RLIMIT_CPU`` and ``RLIMIT_AS``."""
        if _resource_mod is None:
            raise RuntimeError("POSIX resource limits are unavailable on this platform")

        def limiter() -> None:
            _resource_mod.setrlimit(_resource_mod.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            _resource_mod.setrlimit(
                _resource_mod.RLIMIT_AS,
                (memory_mb * 1024 * 1024, memory_mb * 1024 * 1024),
            )

        return limiter

    @staticmethod
    def _set_darwin_alarm(cpu_seconds: int):
        """Return a *preexec_fn* that sets a wall-clock alarm on macOS.

        macOS doesn't support RLIMIT_AS. signal.alarm provides a
        wall-clock timeout that sends SIGALRM after cpu_seconds.
        """
        import signal

        def alarm_limiter() -> None:
            signal.alarm(cpu_seconds)

        return alarm_limiter

    def _assign_to_windows_job_object(self, proc: subprocess.Popen, limits: ResourceLimits | None) -> None:
        """Assign Windows child process to a native Job Object to prevent orphaned processes and restrict resource memory boundaries."""
        import ctypes
        from ctypes import wintypes

        # Windows Kernel32 Constants
        PROCESS_ALL_ACCESS = 0x001F0FFF
        JobObjectExtendedLimitInformation = 9
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
        JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000400
        JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        # 1. Create native Job Object
        h_job = ctypes.windll.kernel32.CreateJobObjectW(None, None)
        if not h_job:
            return

        # 2. Open process handle
        h_proc = ctypes.windll.kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, proc.pid)
        if not h_proc:
            ctypes.windll.kernel32.CloseHandle(h_job)
            return

        # 3. Configure Extended Limit Information structures
        ext_limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE

        if limits:
            if limits.memory_mb > 0:
                flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_JOB_MEMORY
                mem_bytes = limits.memory_mb * 1024 * 1024
                ext_limits.ProcessMemoryLimit = mem_bytes
                ext_limits.JobMemoryLimit = mem_bytes

        ext_limits.BasicLimitInformation.LimitFlags = flags

        # 4. Set Information on Job Object
        res = ctypes.windll.kernel32.SetInformationJobObject(
            h_job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(ext_limits),
            ctypes.sizeof(ext_limits)
        )

        if res:
            # 5. Assign child process to native Job Object
            ctypes.windll.kernel32.AssignProcessToJobObject(h_job, h_proc)

        # Close native handles (OS maintains the job binding as long as the process is alive)
        ctypes.windll.kernel32.CloseHandle(h_proc)

    # Legacy static method kept for backward compatibility.
    def _limit_resources(self) -> None:
        if _resource_mod is None:
            raise RuntimeError("POSIX resource limits are unavailable on this platform")
        _resource_mod.setrlimit(_resource_mod.RLIMIT_CPU, (120, 120))
        memory = 2 * 1024 * 1024 * 1024
        _resource_mod.setrlimit(_resource_mod.RLIMIT_AS, (memory, memory))

    # ------------------------------------------------------------------
    # Command validation
    # ------------------------------------------------------------------

    def _validate_command(self, command: str, cwd: Path | None = None) -> None:
        """Validate *command* against blocklist and/or whitelist.

        Enforces:
        - Blocklist tokens (rm, curl, etc.)
        - Git safety (force push, reset --hard, clean, etc.)
        - python -c denial (inline code execution bypasses shell restrictions)
        - Whitelist/blocklist mode for executables
        """
        stripped = command.strip()
        if not stripped:
            raise ValueError("empty command")

        parts = self._split_command(command)
        if not parts:
            raise ValueError("empty command")
        tokens = {self._executable_name(part) for part in parts}

        # Blocklist is always enforced regardless of mode.
        blocked = tokens & self.blocked_tokens
        if blocked:
            raise ValueError(f"blocked sandbox command token(s): {sorted(blocked)}")

        # Git safety: check for destructive git operations.
        self._check_git_safety(stripped)

        # Block inline Python execution: python -c "..."
        # Allow: python -m pytest, python -m unittest, python script.py
        self._check_python_inline(parts)
        self._check_shell_script_contents(parts, cwd)

        # Split parts by shell operators to validate all chained commands
        operators = {";", "&&", "||", "|", "&"}
        segments: list[list[str]] = []
        current_segment: list[str] = []
        for part in parts:
            if part in operators:
                if current_segment:
                    segments.append(current_segment)
                    current_segment = []
            else:
                current_segment.append(part)
        if current_segment:
            segments.append(current_segment)

        for segment in segments:
            if not segment:
                continue
            executable = self._executable_name(segment[0])
            
            if self.whitelist_mode:
                if executable not in self.command_whitelist:
                    raise ValueError(
                        f"command executable not in whitelist: {executable!r} "
                        f"(allowed: {sorted(self.command_whitelist)})"
                    )
            else:
                if executable not in self.allowed_executables:
                    raise ValueError(
                        f"command executable is not whitelisted: {executable!r}"
                    )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_patch(patch: str) -> None:
        if not patch:
            return
        if patch.startswith("--- /") or patch.startswith("+++ /") or "\n--- /" in patch or "\n+++ /" in patch:
            raise ValueError("absolute paths are not allowed in patches")

    @staticmethod
    def _check_python_inline(parts: list[str]) -> None:
        """Block dangerous inline Python execution.

        Deny: python -c, python3 -c, and nested via bash -c / sh -c
        Allow: python -m pytest, python -m unittest, python script.py
        """
        for i, part in enumerate(parts):
            base = LocalSandbox._executable_name(part)
            # Match python, python3, python3.11, python3.12, etc.
            is_python = base in {"python", "python.exe", "py", "py.exe"} or base.startswith("python3")
            if is_python:
                # Scan for isolated flags that can weaken environment isolation.
                for arg in parts[i + 1:]:
                    if arg.startswith("-") and not arg.startswith("--"):
                        flag_chars = arg[1:]
                        if any(c in flag_chars for c in "IE"):
                            raise ValueError(
                                f"Python flags {arg!r} are blocked in sandbox mode "
                                "to maintain socket-level network interception."
                            )
                if i + 1 < len(parts):
                    next_arg = parts[i + 1]
                    if next_arg == "-c":
                        raise ValueError(
                            "inline python execution (python -c) is denied by sandbox policy; "
                            "use 'python -m <module>' or execute a workspace-local script file"
                        )
            # Check nested: bash -c "python -c ..." or sh -c "python -c ..."
            if base in ("bash", "sh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe") and i + 1 < len(parts):
                next_arg = parts[i + 1]
                is_shell_exec_flag = next_arg.lower() in {"-c", "/c", "-command", "-encodedcommand"}
                if is_shell_exec_flag and i + 2 < len(parts):
                    inner = parts[i + 2]
                    # Scan inner string for python -c patterns
                    import re
                    if re.search(r'\bpython[0-9.]*\s+-c\b', inner):
                        raise ValueError(
                            "inline python execution (python -c) is denied by sandbox policy; "
                            "use 'python -m <module>' or execute a workspace-local script file"
                        )

    @staticmethod
    def _check_git_safety(command: str) -> None:
        """Block destructive git operations in sandbox.

        Enforces:
        - No force push (--force, -f on push)
        - No hard reset (reset --hard)
        - No clean (clean -f, clean -fd)
        - No checkout . (discard all changes)
        - No --no-verify commits
        - No global git config changes
        - No .git directory writes
        """
        normalized = re.sub(r"(?i)\bgit\.exe\b", "git", command.strip())
        if not normalized.startswith("git "):
            return

        deny_patterns = [
            (r"\bgit\s+push\s+.*--force\b", "force push is denied in sandbox"),
            (r"\bgit\s+push\s+-f\b", "force push is denied in sandbox"),
            (r"\bgit\s+push\s+.*--delete\b", "branch delete via push is denied in sandbox"),
            (r"\bgit\s+branch\s+-D\b", "force branch deletion is denied in sandbox"),
            (r"\bgit\s+reset\s+--hard\b", "hard reset is denied in sandbox"),
            (r"\bgit\s+clean\s+-[fd]", "git clean is denied in sandbox"),
            (r"\bgit\s+checkout\s+\.\s*$", "checkout . is denied in sandbox (use stash instead)"),
            (r"\bgit\s+commit\s+.*--no-verify\b", "--no-verify commits are denied in sandbox"),
            (r"\bgit\s+config\s+--global\b", "global git config changes are denied in sandbox"),
            (r"\bgit\s+filter-branch\b", "filter-branch is denied in sandbox"),
            (r"\bgit\s+gc\s+--prune=now", "aggressive gc is denied in sandbox"),
            (r"\bgit\s+reflog\s+expire\s+--expire=now", "reflog expire is denied in sandbox"),
        ]
        for pattern, reason in deny_patterns:
            if re.search(pattern, normalized):
                try:
                    from bagel.runtime.observability import get_metrics_collector
                    get_metrics_collector().record_action_prevented(reason.split(" ")[0])
                except Exception:
                    pass
                raise ValueError(reason)

    @staticmethod
    def _check_shell_script_contents(parts: list[str], cwd: Path | None) -> None:
        """Scan directly executed shell scripts for sandbox-bypass commands."""
        if cwd is None:
            return
        for i, part in enumerate(parts):
            part_name = LocalSandbox._executable_name(part)
            is_shell = part_name in {"bash", "sh", "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe"}
            is_direct_script = (
                part.startswith("./")
                or part.lower().endswith((".sh", ".cmd", ".bat", ".ps1"))
            )
            
            if not is_shell and not is_direct_script:
                continue
                
            script_arg = None
            if is_shell:
                for arg in parts[i + 1:]:
                    if arg.lower() in {"-c", "/c", "-command", "-encodedcommand"}:
                        break
                    if arg.startswith("-"):
                        continue
                    script_arg = arg
                    break
            else:
                script_arg = part
                
            if not script_arg:
                continue
                
            script_path = Path(script_arg)
            if not script_path.is_absolute():
                script_path = cwd / script_path
            try:
                resolved_script = script_path.resolve()
                resolved_cwd = cwd.resolve()
                if resolved_cwd not in resolved_script.parents and resolved_script != resolved_cwd:
                    raise ValueError("shell script path escapes workspace")
                if not resolved_script.is_file():
                    continue
                content = resolved_script.read_text(encoding="utf-8", errors="replace")[:50_000]
            except OSError:
                continue

            import re
            if re.search(r"\bpython[0-9.]*\s+-c\b", content):
                raise ValueError(
                    "inline python execution (python -c) is denied by sandbox policy; "
                    "shell scripts may not wrap inline Python"
                )
            blocked = sorted(token for token in LocalSandbox.blocked_tokens if re.search(rf"\b{re.escape(token)}\b", content))
            if blocked:
                raise ValueError(f"blocked sandbox command token(s) in shell script: {blocked}")
            break

    @staticmethod
    def _is_windows() -> bool:
        return platform.system() == "Windows"

    @staticmethod
    def _split_command(command: str) -> list[str]:
        """Split a command for policy inspection without assuming POSIX syntax."""
        try:
            return shlex.split(command, posix=not LocalSandbox._is_windows())
        except ValueError:
            if LocalSandbox._is_windows():
                return command.split()
            raise

    @staticmethod
    def _executable_name(token: str) -> str:
        """Return a normalized executable token for cross-platform checks."""
        cleaned = token.strip().strip("\"'")
        return Path(cleaned.replace("\\", "/")).name.lower()

    @staticmethod
    def _quote_shell_arg(value: str) -> str:
        """Quote one argument for the host shell."""
        if LocalSandbox._is_windows():
            return subprocess.list2cmdline([value.replace("/", "\\")])
        return shlex.quote(value)

    @staticmethod
    def _wrap_shell_command(command: str) -> str:
        """Wrap an opaque command in the host platform shell."""
        if LocalSandbox._is_windows():
            return f"cmd /c {subprocess.list2cmdline([command])}"
        return f"bash -c {shlex.quote(command)}"

    @staticmethod
    def _summarize(result: CommandResult) -> str:
        text = "\n".join([result.stdout, result.stderr]).strip()
        if not text:
            return f"exit_code={result.exit_code}"
        lines = [line for line in text.splitlines() if line.strip()]
        tail = "\n".join(lines[-20:])
        return tail[:4000]

    def _snapshot_artifacts(self, cwd: Path, logs_dir: Path | None) -> str | None:
        if logs_dir is None:
            return None
        logs_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        for path in sorted(cwd.rglob("*")):
            if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                digest.update(str(path.relative_to(cwd)).encode("utf-8"))
                digest.update(str(stat.st_size).encode("utf-8"))
                digest.update(str(int(stat.st_mtime)).encode("utf-8"))
        snapshot = digest.hexdigest()
        snapshot_file = logs_dir / "artifact_snapshots.jsonl"
        with snapshot_file.open("a", encoding="utf-8") as handle:
            handle.write(snapshot + "\n")
        return snapshot

    def _emit_event(self, event: Any) -> None:
        if self._on_event is None:
            return
        try:
            self._on_event(event)
        except Exception:
            pass

    def cancel_all(self) -> None:
        """Terminate all active subprocesses running in this sandbox."""
        import signal
        for p in list(self.active_processes):
            try:
                if hasattr(os, "killpg") and hasattr(os, "setsid"):
                    try:
                        os.killpg(p.pid, signal.SIGKILL)
                    except Exception:
                        pass
                else:
                    p.kill()
            except Exception:
                pass
        self.active_processes.clear()
