"""Git integration — logical commit granularity and CI async daemon."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class CommitUnit:
    """A logical commit unit with a clear intent."""
    message: str
    files: list[str]
    diff_stats: dict[str, Any] = None  # filled after commit


class GitManager:
    """Advanced git operations for workflow integration."""

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    def create_commit(self, message: str, files: list[str] | None = None) -> CommitUnit:
        """Create a commit, optionally staging only specific files."""
        if files:
            for f in files:
                self._run(["add", f])
        else:
            self._run(["add", "-A"])

        self._run(["commit", "-m", message, "--allow-empty"])
        return CommitUnit(message=message, files=files or [])

    def get_diff_stats(self) -> dict[str, int]:
        """Get diff statistics: files changed, lines added/removed."""
        result = self._run(["diff", "--stat", "HEAD~1", "HEAD"], check=False)
        # Parse last line: "5 files changed, 120 insertions(+), 30 deletions(-)"
        stats = {"files_changed": 0, "lines_added": 0, "lines_removed": 0}
        if result.returncode == 0 and result.stdout:
            for line in result.stdout.strip().split("\n"):
                if "file" in line and "changed" in line:
                    parts = line.split(",")
                    for part in parts:
                        part = part.strip()
                        if "file" in part:
                            stats["files_changed"] = int("".join(c for c in part if c.isdigit()) or "0")
                        elif "insertion" in part:
                            stats["lines_added"] = int("".join(c for c in part if c.isdigit()) or "0")
                        elif "deletion" in part:
                            stats["lines_removed"] = int("".join(c for c in part if c.isdigit()) or "0")
        return stats

    def get_current_branch(self) -> str:
        result = self._run(["rev-parse", "--abbrev-ref", "HEAD"])
        return result.stdout.strip()

    def get_log(self, n: int = 10) -> list[dict[str, str]]:
        """Get recent commit log as structured data."""
        result = self._run(
            ["log", f"-{n}", "--pretty=format:%h|%s|%an|%ar"],
            check=False,
        )
        if result.returncode != 0:
            return []
        commits = []
        for line in result.stdout.strip().split("\n"):
            parts = line.split("|", 3)
            if len(parts) >= 3:
                commits.append({
                    "hash": parts[0],
                    "message": parts[1],
                    "author": parts[2],
                    "time": parts[3] if len(parts) > 3 else "",
                })
        return commits

    def _run(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", *args],
            cwd=self._workspace,
            text=True,
            capture_output=True,
            timeout=30,
        )
        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode, ["git", *args], result.stdout, result.stderr
            )
        return result
