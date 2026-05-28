from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class ToolResult:
    """Represents the output of executing an ACI Tool."""

    def __init__(
        self,
        success: bool,
        output: str,
        error: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.success = success
        self.output = output
        self.error = error
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "metadata": self.metadata,
        }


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
    """Abstract base class for all Agent-Computer Interface (ACI) tools."""

    name: str = ""
    description: str = ""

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
