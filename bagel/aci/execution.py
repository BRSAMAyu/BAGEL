from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

from bagel.aci.tool_base import Tool, ToolResult, validate_path_in_workspace

# Credentials stripped from all subprocess environments
_SENSITIVE_ENV_PREFIXES = (
    "AWS_", "GCP_", "AZURE_", "HEROKU_", "DOCKER_",
    "SECRET", "TOKEN", "PASSWORD", "PRIVATE_KEY",
    "DATABASE_URL", "REDIS_URL", "MONGO",
    "SSH_", "PGPASSWORD", "MYSQL_PWD", "NPM_TOKEN",
    "ANTHROPIC_", "OPENAI_", "MINIMAX_", "GLM_", "BIGMODEL_",
    "GITHUB_TOKEN", "GH_TOKEN",
)

# Allowed executables for run_command (allowlist approach)
ALLOWED_EXECUTABLES = frozenset({
    "python", "python3", "pip", "pip3", "pytest", "pylint", "mypy", "ruff",
    "npm", "npx", "yarn", "pnpm", "node",
    "cargo", "rustc", "go", "make", "cmake",
    "git", "grep", "find", "ls", "cat", "head", "tail", "wc",
    "sort", "uniq", "awk", "sed", "echo", "printf", "tr", "cut", "tee",
    "tox", "nox", "hatch",
    "uv", "poetry", "pipenv",
    "mkdir", "cp", "mv", "touch", "chmod", "diff", "file", "which",
})


def _build_safe_env() -> dict[str, str]:
    """Build a minimal environment with sensitive credentials stripped."""
    env = dict(os.environ)
    keys_to_remove = [
        k for k in env
        if any(k.upper().startswith(p) for p in _SENSITIVE_ENV_PREFIXES)
    ]
    for k in keys_to_remove:
        del env[k]
    if "CC" in env:
        del env["CC"]
    if "CXX" in env:
        del env["CXX"]
    return env


class RunTestsTool(Tool):
    """ACI Smart test execution tool."""

    name = "run_tests"
    description = (
        "Run the test suite inside the workspace. "
        "Arguments: 'test_file' (str, optional, relative path to a specific test file), "
        "'test_name' (str, optional, name of a specific test method/class), "
        "'timeout' (int, optional, execution timeout in seconds, default 60). "
        "Returns a structured summary of passed/failed tests and parsed traceback failures."
    )

    @property
    def is_read_only(self) -> bool:
        return False

    @property
    def is_concurrency_safe(self) -> bool:
        return False

    @property
    def permission_scope(self) -> str:
        return "workspace"

    @property
    def timeout_s(self) -> int:
        return 120

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        test_file = args.get("test_file")
        test_name = args.get("test_name")
        timeout = args.get("timeout", 60)

        # Validate test_file stays within workspace
        if test_file:
            safe_path = validate_path_in_workspace(workspace, test_file)
            if safe_path is None:
                return ToolResult(False, "", error=f"Test file path escapes workspace: {test_file}")

        # Validate test_name contains only safe characters
        if test_name and not re.match(r'^[a-zA-Z0-9_.\[\] ]+$', test_name):
            return ToolResult(False, "", error=f"Invalid test_name characters: {test_name}")

        venv_python = workspace / ".venv" / "bin" / "python"
        pytest_bin = workspace / ".venv" / "bin" / "pytest"

        cmd = []
        if pytest_bin.exists():
            cmd.append(str(pytest_bin))
        elif venv_python.exists():
            cmd.extend([str(venv_python), "-m", "pytest"])
        else:
            cmd.append("pytest")

        if test_file:
            target = test_file
            if test_name:
                target += f"::{test_name}"
            cmd.append(target)

        try:
            result = subprocess.run(
                cmd,
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout,
                env=_build_safe_env(),
            )

            stdout_str = result.stdout or ""
            stderr_str = result.stderr or ""
            exit_code = result.returncode

            from bagel.aci.traceback_parser import TracebackParser
            parser = TracebackParser()
            trace = parser.parse(stdout_str + "\n" + stderr_str)
            formatted_trace = parser.format_for_model(trace)

            summary = f"Exit code: {exit_code}\n\n=== Parsed Traceback Errors ===\n{formatted_trace}\n"

            raw_lines = (stdout_str + "\n" + stderr_str).splitlines()
            if len(raw_lines) > 100:
                raw_truncated = "\n".join(raw_lines[-100:])
                summary += f"\n=== Raw Output (Last 100 Lines Truncated) ===\n{raw_truncated}"
            else:
                summary += f"\n=== Raw Output ===\n" + "\n".join(raw_lines)

            passed_match = re.search(r"(\d+)\s+passed", stdout_str)
            failed_match = re.search(r"(\d+)\s+failed", stdout_str)
            passed_count = int(passed_match.group(1)) if passed_match else (stdout_str.count(" . ") + stdout_str.count("PASSED"))
            failed_count = int(failed_match.group(1)) if failed_match else (stdout_str.count(" F ") + stdout_str.count("FAILED"))

            metadata = {
                "exit_code": exit_code,
                "passed": passed_count,
                "failed": failed_count,
                "errors": [err.model_dump() for err in trace.errors] if hasattr(trace, "errors") else [],
            }

            return ToolResult(
                success=(exit_code == 0),
                output=summary,
                metadata=metadata,
            )

        except subprocess.TimeoutExpired:
            return ToolResult(False, "", error=f"Test run timed out after {timeout} seconds.")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to run tests: {e}")


class RunCommandTool(Tool):
    """ACI sandboxed/restricted shell execution tool."""

    name = "run_command"
    description = (
        "Execute a shell command in the workspace directory. "
        "Arguments: 'command' (str, required). "
        "Returns stdout, stderr, and exit code. Outputs are truncated to 500 lines maximum."
    )

    @property
    def is_read_only(self) -> bool:
        return False

    @property
    def is_concurrency_safe(self) -> bool:
        return False

    @property
    def permission_scope(self) -> str:
        return "dangerous"

    @property
    def timeout_s(self) -> int:
        return 60

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        command = args.get("command")
        if not command:
            return ToolResult(False, "", error="Argument 'command' is required.")

        # Parse command into argv (shell=False)
        try:
            argv = shlex.split(command)
        except ValueError as e:
            return ToolResult(False, "", error=f"Invalid command syntax: {e}")

        if not argv:
            return ToolResult(False, "", error="Empty command.")

        # Allowlist check on the executable
        executable = Path(argv[0]).name.lower()
        if executable not in ALLOWED_EXECUTABLES:
            return ToolResult(
                False, "",
                error=f"Command rejected: '{executable}' is not in the allowed executables list. "
                      f"Allowed: {', '.join(sorted(ALLOWED_EXECUTABLES))}"
            )

        try:
            result = subprocess.run(
                argv,
                shell=False,
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=60,
                env=_build_safe_env(),
            )

            stdout_str = result.stdout or ""
            stderr_str = result.stderr or ""
            exit_code = result.returncode

            output_lines = []
            if stdout_str:
                output_lines.append("=== STDOUT ===")
                stdout_lines = stdout_str.splitlines()
                if len(stdout_lines) > 500:
                    output_lines.extend(stdout_lines[:500])
                    output_lines.append(f"\n[STDOUT truncated: {len(stdout_lines) - 500} lines omitted]")
                else:
                    output_lines.extend(stdout_lines)

            if stderr_str:
                output_lines.append("\n=== STDERR ===")
                stderr_lines = stderr_str.splitlines()
                if len(stderr_lines) > 500:
                    output_lines.extend(stderr_lines[:500])
                    output_lines.append(f"\n[STDERR truncated: {len(stderr_lines) - 500} lines omitted]")
                else:
                    output_lines.extend(stderr_lines)

            full_output = f"Command exited with code {exit_code}\n" + "\n".join(output_lines)

            return ToolResult(
                success=(exit_code == 0),
                output=full_output,
                metadata={"exit_code": exit_code},
            )

        except subprocess.TimeoutExpired:
            return ToolResult(False, "", error="Command timed out after 60 seconds.")
        except FileNotFoundError:
            return ToolResult(False, "", error=f"Command not found: {argv[0]}")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to execute command: {e}")
