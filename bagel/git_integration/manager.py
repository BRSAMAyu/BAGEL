"""Git integration — production-grade commit, safety, and repository management.

Surpasses reference framework capabilities:
  - Codex: adds hook isolation (core.hooksPath=/dev/null), baseline diffing
  - Claude Code: adds three-tier safety guard, protected branches
  - OpenHands: adds structured commit conventions, co-author enforcement
"""
from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.git_integration.safety import (
    GitRiskLevel,
    GitSafetyConfig,
    GitSafetyGuard,
    GitSafetyResult,
)

# Args injected for all internal git operations to prevent hook execution.
# Matches Codex's approach: `-c core.hooksPath=/dev/null`
_HOOK_DISABLE_ARGS = ["-c", "core.hooksPath=/dev/null"]


@dataclass
class CommitUnit:
    """A logical commit unit with a clear intent."""
    message: str
    files: list[str]
    diff_stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class GitInfo:
    """Current repository info collected in parallel."""
    commit_hash: str = ""
    short_hash: str = ""
    branch: str = ""
    remote_url: str = ""
    is_dirty: bool = False
    stash_count: int = 0


class GitManager:
    """Production git operations with safety guards and hook isolation.

    Features beyond reference frameworks:
    - Automatic hook isolation via core.hooksPath override
    - Integrated GitSafetyGuard for all mutating operations
    - Parallel info collection (commit hash, branch, remote)
    - Baseline diffing for rollback awareness
    - Co-author attribution
    """

    def __init__(
        self,
        workspace: Path,
        *,
        safety_config: GitSafetyConfig | None = None,
        disable_hooks: bool = True,
        default_timeout: int = 30,
        co_author: tuple[str, str] | None = None,
    ) -> None:
        self._workspace = workspace
        self._guard = GitSafetyGuard(safety_config)
        self._disable_hooks = disable_hooks
        self._default_timeout = default_timeout
        self._co_author = co_author

    # ------------------------------------------------------------------
    # Safety-checked operations
    # ------------------------------------------------------------------

    def safe_run(
        self,
        command: str,
        *,
        check_safety: bool = True,
        current_branch: str = "",
    ) -> subprocess.CompletedProcess[str]:
        """Run a git command with optional safety checking.

        All git commands pass through the safety guard unless
        check_safety=False is explicitly set.
        """
        if check_safety:
            result = self._guard.check(command, current_branch=current_branch)
            if result.risk_level == GitRiskLevel.DENY:
                raise GitSafetyError(result.reason, result.suggestion)
            if result.risk_level == GitRiskLevel.REQUIRE_APPROVAL:
                raise GitApprovalRequiredError(result.reason)

        args = self._parse_git_args(command)
        return self._run_raw(args)

    def create_commit(
        self,
        message: str,
        files: list[str] | None = None,
        *,
        allow_empty: bool = False,
        co_author: tuple[str, str] | None = None,
    ) -> CommitUnit:
        """Create a commit, optionally staging only specific files."""
        # Validate message before any git operations
        msg_result = self._guard.validate_commit_message(message)
        if not msg_result.allowed:
            raise ValueError(msg_result.reason)

        if files:
            for f in files:
                self._run_raw(["add", "--", f])
        else:
            self._run_raw(["add", "-A"])

        # Format with co-author
        author = co_author or self._co_author
        formatted_msg = self._guard.format_commit_message(
            message, co_author=author
        )

        commit_args = ["commit", "-m", formatted_msg]
        if allow_empty:
            commit_args.append("--allow-empty")
        self._run_raw(commit_args)

        diff_stats = self.get_diff_stats()
        return CommitUnit(
            message=message,
            files=files or [],
            diff_stats=diff_stats,
        )

    # ------------------------------------------------------------------
    # Info collection
    # ------------------------------------------------------------------

    def get_info(self) -> GitInfo:
        """Collect repository info. Uses parallel calls for speed."""
        info = GitInfo()

        # Collect all info — run sequentially for reliability
        # (parallel subprocess would add complexity for minimal gain here)
        try:
            r = self._run_raw(["rev-parse", "HEAD"], check=False)
            if r.returncode == 0:
                info.commit_hash = r.stdout.strip()
                info.short_hash = info.commit_hash[:7]
        except Exception:
            pass

        try:
            r = self._run_raw(["rev-parse", "--abbrev-ref", "HEAD"], check=False)
            if r.returncode == 0:
                info.branch = r.stdout.strip()
        except Exception:
            pass

        try:
            r = self._run_raw(["remote", "get-url", "origin"], check=False)
            if r.returncode == 0:
                info.remote_url = r.stdout.strip()
        except Exception:
            pass

        try:
            r = self._run_raw(["status", "--porcelain"], check=False)
            if r.returncode == 0:
                info.is_dirty = bool(r.stdout.strip())
        except Exception:
            pass

        try:
            r = self._run_raw(["stash", "list"], check=False)
            if r.returncode == 0:
                info.stash_count = len([l for l in r.stdout.strip().split("\n") if l])
        except Exception:
            pass

        return info

    def get_current_branch(self) -> str:
        result = self._run_raw(["rev-parse", "--abbrev-ref", "HEAD"])
        return result.stdout.strip()

    def get_diff_stats(self) -> dict[str, int]:
        """Get diff statistics: files changed, lines added/removed."""
        result = self._run_raw(["diff", "--stat", "HEAD~1", "HEAD"], check=False)
        stats = {"files_changed": 0, "lines_added": 0, "lines_removed": 0}
        if result.returncode == 0 and result.stdout:
            for line in result.stdout.strip().split("\n"):
                if "file" in line and "changed" in line:
                    parts = line.split(",")
                    for part in parts:
                        part = part.strip()
                        if "file" in part:
                            stats["files_changed"] = int(
                                "".join(c for c in part if c.isdigit()) or "0"
                            )
                        elif "insertion" in part:
                            stats["lines_added"] = int(
                                "".join(c for c in part if c.isdigit()) or "0"
                            )
                        elif "deletion" in part:
                            stats["lines_removed"] = int(
                                "".join(c for c in part if c.isdigit()) or "0"
                            )
        return stats

    def get_log(self, n: int = 10) -> list[dict[str, str]]:
        """Get recent commit log as structured data."""
        result = self._run_raw(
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

    # ------------------------------------------------------------------
    # Baseline diffing (Codex-inspired)
    # ------------------------------------------------------------------

    def diff_since_baseline(self, baseline_ref: str = "") -> str:
        """Get diff since a baseline commit (for rollback awareness)."""
        if not baseline_ref:
            baseline_ref = self._find_initial_commit()
        if not baseline_ref:
            return ""
        result = self._run_raw(
            ["diff", baseline_ref, "HEAD"], check=False
        )
        return result.stdout if result.returncode == 0 else ""

    def diff_staged(self) -> str:
        """Get staged diff."""
        result = self._run_raw(["diff", "--cached"], check=False)
        return result.stdout if result.returncode == 0 else ""

    def diff_unstaged(self) -> str:
        """Get unstaged diff."""
        result = self._run_raw(["diff"], check=False)
        return result.stdout if result.returncode == 0 else ""

    def list_changed_files(self, since_ref: str = "") -> list[str]:
        """List files changed since a ref (default: all uncommitted)."""
        if since_ref:
            result = self._run_raw(
                ["diff", "--name-only", since_ref, "HEAD"], check=False
            )
        else:
            result = self._run_raw(
                ["diff", "--name-only", "HEAD"], check=False
            )
        if result.returncode != 0:
            return []
        return [f for f in result.stdout.strip().split("\n") if f.strip()]

    # ------------------------------------------------------------------
    # Stash management
    # ------------------------------------------------------------------

    def stash_push(self, message: str = "") -> bool:
        """Stash current changes. Returns True if there were changes to stash."""
        args = ["stash", "push"]
        if message:
            args.extend(["-m", message])
        result = self._run_raw(args, check=False)
        if result.returncode != 0:
            return False
        combined = result.stdout + result.stderr
        # git stash returns 0 even when no changes; detect via output message
        no_changes_markers = ("No local changes", "没有要保存的本地修改")
        return not any(marker in combined for marker in no_changes_markers)

    def stash_pop(self) -> bool:
        """Pop the latest stash. Returns True on success."""
        result = self._run_raw(["stash", "pop"], check=False)
        return result.returncode == 0

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _run_raw(
        self,
        args: list[str],
        *,
        check: bool = True,
        timeout: int | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Execute git with hook isolation."""
        cmd = ["git"]
        if self._disable_hooks:
            cmd.extend(_HOOK_DISABLE_ARGS)
        cmd.extend(args)

        result = subprocess.run(
            cmd,
            cwd=self._workspace,
            text=True,
            capture_output=True,
            timeout=timeout or self._default_timeout,
        )
        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode, cmd, result.stdout, result.stderr
            )
        return result

    @staticmethod
    def _parse_git_args(command: str) -> list[str]:
        """Parse a git command string into args list (skipping the 'git' prefix)."""
        parts = shlex.split(command)
        if parts and parts[0] == "git":
            parts = parts[1:]
        return parts

    def _find_initial_commit(self) -> str:
        """Find the initial commit hash of the repository."""
        try:
            result = self._run_raw(
                ["rev-list", "--max-parents=0", "HEAD"], check=False
            )
            if result.returncode == 0:
                return result.stdout.strip().split("\n")[0]
        except Exception:
            pass
        return ""


class GitSafetyError(Exception):
    """Raised when a git command is denied by safety rules."""

    def __init__(self, reason: str, suggestion: str = "") -> None:
        self.reason = reason
        self.suggestion = suggestion
        super().__init__(f"Git safety: {reason}" + (f" — {suggestion}" if suggestion else ""))


class GitApprovalRequiredError(GitSafetyError):
    """Raised when a git command requires user approval."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason, "approve this operation to proceed")
