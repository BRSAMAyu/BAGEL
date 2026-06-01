from __future__ import annotations

import hashlib
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


# Maximum output length before truncation (characters).
MAX_OUTPUT_LENGTH = 30_000


class ToolResult:
    """Represents the output of executing an ACI Tool.

    Inspired by Claude Code's ToolResult (structured output with truncation
    and artifact references) and OpenCode's ToolResponse (error flag, metadata).

    Attributes
    ----------
    success:
        Whether the tool invocation completed without errors.
    output:
        The primary text output (stdout / formatted result).
    error:
        Error message if ``success`` is False, otherwise None.
    metadata:
        Arbitrary key-value metadata (exit code, duration, file count, etc.).
    result_id:
        Stable unique identifier for this result (for FIG cross-referencing).
    output_hash:
        SHA-256 hash of the output (for dedup and compaction).
    artifact_paths:
        Paths to files created or modified by this tool call.
    truncated:
        True if output was truncated to fit MAX_OUTPUT_LENGTH.
    """

    def __init__(
        self,
        success: bool,
        output: str,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
        result_id: str | None = None,
        artifact_paths: list[str] | None = None,
    ) -> None:
        self.success = success
        self.error = error
        self.metadata = metadata or {}
        self.result_id = result_id or uuid.uuid4().hex[:12]
        self.artifact_paths = artifact_paths or []

        # Truncation (OpenCode pattern: cap at MAX_OUTPUT_LENGTH with notice)
        self.truncated = len(output) > MAX_OUTPUT_LENGTH
        if self.truncated:
            line_count = output.count("\n") + 1
            self.output = (
                output[:MAX_OUTPUT_LENGTH]
                + f"\n\n... [{line_count} total lines, output truncated at {MAX_OUTPUT_LENGTH} chars]"
            )
        else:
            self.output = output

        # Hash for dedup / compaction
        self.output_hash = hashlib.sha256(self.output.encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "output": self.output,
            "output_hash": self.output_hash,
            "error": self.error,
            "metadata": self.metadata,
            "result_id": self.result_id,
            "artifact_paths": self.artifact_paths,
            "truncated": self.truncated,
        }

    def render_for_model(self) -> str:
        """Render a model-friendly representation of the result.

        For truncated results, includes the hash so the model can request
        more content if needed.  For errors, prefixes with [ERROR].
        """
        if not self.success:
            return f"[ERROR] {self.error or self.output}"
        prefix = f"<result {self.result_id} hash={self.output_hash}>\n" if self.truncated else ""
        suffix = "\n</result>" if self.truncated else ""
        return f"{prefix}{self.output}{suffix}"


def validate_path_in_workspace(workspace: Path, path_str: str) -> Path | None:
    """Validate that a path resolves within the workspace boundary.

    Returns the resolved path if safe, or None if the path escapes the workspace.
    Prevents path traversal attacks (e.g. '../../../etc/passwd').
    """
    workspace_root = workspace.resolve()
    target = (workspace / path_str).resolve()
    try:
        target.relative_to(workspace_root)
    except ValueError:
        return None
    return target


class Tool(ABC):
    """Abstract base class for all Agent-Computer Interface (ACI) tools.

    Subclasses should override the metadata properties (is_read_only,
    is_concurrency_safe, permission_scope) to declare their safety
    characteristics.  The runtime uses these for scheduling, permission
    gating, and parallel execution decisions.

    Design influenced by:
      - Claude Code: isReadOnly(input), isConcurrencySafe(input), checkPermissions
      - Codex: approval_keys, sandbox_permissions, exec_approval_requirement
      - OpenCode: ToolInfo + ToolResponse, simple but clean interface
    """

    name: str = ""
    description: str = ""

    # ---- Metadata properties (override in subclasses) ----

    @property
    def is_read_only(self) -> bool:
        """True if the tool never mutates filesystem or process state."""
        return False

    @property
    def is_concurrency_safe(self) -> bool:
        """True if simultaneous invocations from parallel agents are safe."""
        return False

    @property
    def modifies_files(self) -> bool:
        """True if the tool may create, edit, or delete files."""
        return not self.is_read_only

    @property
    def permission_scope(self) -> str:
        """Coarse-grained permission category: workspace, system, network, dangerous."""
        return "workspace"

    @property
    def timeout_s(self) -> int:
        """Default wall-clock timeout for a single invocation."""
        return 30

    def check_permissions(self, args: dict[str, Any], workspace: Path) -> str | None:
        """Validate arguments against the current permission mode.

        Returns None if allowed, or a human-readable denial reason.
        Subclasses should override for custom permission logic.
        """
        return None

    @abstractmethod
    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        """Run the tool inside the specified workspace with provided arguments.

        Parameters
        ----------
        workspace: Path
            The absolute path of the active codebase workspace.
        args: dict
            A dictionary containing tool arguments.

        Returns
        -------
        ToolResult
        """
        pass
