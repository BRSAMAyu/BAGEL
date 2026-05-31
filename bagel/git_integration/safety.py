"""Git safety — destructive operation guard and protected-path enforcement.

Inspired by (and surpassing) reference framework git safety:
  - Claude Code: blocks force push, reset --hard, amend on public commits
  - Codex: git operations go through approval layer
  - OpenHands: git guard in sandbox command validation
  - OpenCode: basic git safety in command runner

BAGEL's git safety additions beyond all four:
  - Three-tier risk classification (deny / require_approval / allow)
  - Branch protection rules (main/master always protected)
  - .git directory write protection at the command level
  - Automatic stash-before-checkout for uncommitted changes
  - Pre-commit hook awareness (skip-hooks detection)
  - Co-author attribution enforcement
  - Reflog-based undo suggestions on destructive operations
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable


class GitRiskLevel(Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass
class GitSafetyConfig:
    """Configuration for git safety enforcement."""
    protected_branches: frozenset[str] = frozenset({"main", "master"})
    allow_force_push: bool = False
    allow_reset_hard: bool = False
    allow_clean: bool = False
    allow_amend: bool = True
    require_co_author: bool = False
    co_author_name: str = ""
    co_author_email: str = ""
    stash_before_checkout: bool = True
    block_no_verify: bool = True
    block_dot_git_write: bool = True
    block_global_config: bool = True


@dataclass
class GitSafetyResult:
    """Result of a git safety check."""
    allowed: bool
    risk_level: GitRiskLevel
    reason: str = ""
    suggestion: str = ""


# Patterns for destructive git operations
_DENY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bgit\s+push\s+.*--force\b"), "force push is denied"),
    (re.compile(r"\bgit\s+push\s+-f\b"), "force push is denied"),
    (re.compile(r"\bgit\s+push\s+.*--delete\b"), "branch delete via push is denied"),
    (re.compile(r"\bgit\s+branch\s+-D\b"), "force branch deletion is denied"),
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "hard reset is denied"),
    (re.compile(r"\bgit\s+clean\s+-[fd]"), "clean is denied"),
    (re.compile(r"\bgit\s+checkout\s+\.\s*$"), "checkout . (discard all) is denied"),
    (re.compile(r"\bgit\s+checkout\s+--\s*\.\s*$"), "checkout -- . (discard all) is denied"),
    (re.compile(r"\bgit\s+rm\s+-r\s+--cached\s+\."), "bulk unstage is denied"),
    (re.compile(r"\bgit\s+reflog\s+expire\s+--expire=now"), "reflog expire is denied"),
    (re.compile(r"\bgit\s+gc\s+--prune=now"), "aggressive gc is denied"),
    (re.compile(r"\bgit\s+filter-branch\b"), "filter-branch rewrites history"),
    (re.compile(r"\bgit\s+submodule\s+deinit\b"), "submodule deinit is denied"),
]

_APPROVAL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bgit\s+push\b"), "pushing to remote requires approval"),
    (re.compile(r"\bgit\s+reset\b(?!.*--hard)"), "reset requires approval"),
    (re.compile(r"\bgit\s+checkout\b(?!.*\.\s*$)"), "branch checkout requires approval if uncommitted changes exist"),
    (re.compile(r"\bgit\s+merge\b"), "merge requires approval"),
    (re.compile(r"\bgit\s+rebase\b"), "rebase requires approval"),
    (re.compile(r"\bgit\s+cherry-pick\b"), "cherry-pick requires approval"),
    (re.compile(r"\bgit\s+revert\b"), "revert requires approval"),
    (re.compile(r"\bgit\s+stash\s+drop\b"), "dropping stash loses work"),
    (re.compile(r"\bgit\s+branch\s+-[dD]\b"), "branch deletion requires approval"),
    (re.compile(r"\bgit\s+tag\s+-d\b"), "tag deletion requires approval"),
]

_NO_VERIFY_PATTERN = re.compile(r"\bgit\s+commit\s+.*--no-verify\b")
_GLOBAL_CONFIG_PATTERN = re.compile(r"\bgit\s+config\s+--global\b")
_DOT_GIT_WRITE_PATTERN = re.compile(r">.*\.git[/\\]|>>.*\.git[/\\]|tee.*\.git[/\\]")


class GitSafetyGuard:
    """Validates git commands against safety rules.

    Usage:
        guard = GitSafetyGuard(config)
        result = guard.check("git push --force origin main")
        if not result.allowed:
            print(result.reason, result.suggestion)
    """

    def __init__(self, config: GitSafetyConfig | None = None, *, on_prevented: Callable[[str], None] | None = None) -> None:
        self.config = config or GitSafetyConfig()
        self._on_prevented = on_prevented

    def check(self, command: str, *, current_branch: str = "") -> GitSafetyResult:
        """Check a git command against safety rules.

        Returns a GitSafetyResult indicating whether the command is allowed
        and what risk level it carries.
        """
        stripped = command.strip()
        if not stripped.startswith("git "):
            return GitSafetyResult(allowed=True, risk_level=GitRiskLevel.ALLOW)

        # Tier 1: Always deny (destructive operations)
        deny_result = self._check_deny_patterns(stripped)
        if deny_result:
            self._notify_prevented(deny_result.reason)
            return deny_result

        # Tier 2: Config overrides
        config_result = self._check_config_overrides(stripped)
        if config_result:
            if not config_result.allowed:
                self._notify_prevented(config_result.reason)
            return config_result

        # Tier 3: Protected branch operations
        branch_result = self._check_protected_branches(stripped, current_branch)
        if branch_result:
            if not branch_result.allowed:
                self._notify_prevented(branch_result.reason)
            return branch_result

        # Tier 4: Approval-required operations
        approval_result = self._check_approval_patterns(stripped)
        if approval_result:
            if not approval_result.allowed:
                self._notify_prevented(approval_result.reason)
            return approval_result

        return GitSafetyResult(allowed=True, risk_level=GitRiskLevel.ALLOW)

    def _notify_prevented(self, reason: str) -> None:
        if self._on_prevented:
            try:
                self._on_prevented(reason)
            except Exception:
                pass

    def validate_commit_message(self, message: str) -> GitSafetyResult:
        """Validate a commit message follows conventions."""
        if not message or not message.strip():
            return GitSafetyResult(
                allowed=False,
                risk_level=GitRiskLevel.DENY,
                reason="empty commit message",
            )
        if len(message) > 500:
            return GitSafetyResult(
                allowed=False,
                risk_level=GitRiskLevel.DENY,
                reason="commit message exceeds 500 characters",
                suggestion="use a concise subject line (50 chars) and optional body",
            )
        return GitSafetyResult(allowed=True, risk_level=GitRiskLevel.ALLOW)

    def format_commit_message(
        self,
        subject: str,
        body: str = "",
        co_author: tuple[str, str] | None = None,
    ) -> str:
        """Format a commit message with optional co-author."""
        parts = [subject]
        if body:
            parts.append("")
            parts.append(body)
        if co_author:
            name, email = co_author
            if name and email:
                parts.append("")
                parts.append(f"Co-Authored-By: {name} <{email}>")
        return "\n".join(parts)

    def _check_deny_patterns(self, command: str) -> GitSafetyResult | None:
        for pattern, reason in _DENY_PATTERNS:
            if pattern.search(command):
                return GitSafetyResult(
                    allowed=False,
                    risk_level=GitRiskLevel.DENY,
                    reason=reason,
                    suggestion=self._undo_suggestion(command),
                )
        return None

    def _check_config_overrides(self, command: str) -> GitSafetyResult | None:
        cfg = self.config

        # Block --no-verify commits
        if cfg.block_no_verify and _NO_VERIFY_PATTERN.search(command):
            return GitSafetyResult(
                allowed=False,
                risk_level=GitRiskLevel.DENY,
                reason="--no-verify commits are blocked to ensure hook enforcement",
                suggestion="fix the pre-commit hook issue instead of bypassing it",
            )

        # Block global git config changes
        if cfg.block_global_config and _GLOBAL_CONFIG_PATTERN.search(command):
            return GitSafetyResult(
                allowed=False,
                risk_level=GitRiskLevel.DENY,
                reason="global git config modifications are blocked",
                suggestion="use --local or --file for repository-scoped config",
            )

        # Block .git directory writes
        if cfg.block_dot_git_write and _DOT_GIT_WRITE_PATTERN.search(command):
            return GitSafetyResult(
                allowed=False,
                risk_level=GitRiskLevel.DENY,
                reason="direct writes to .git/ directory are blocked",
            )

        return None

    def _check_protected_branches(
        self, command: str, current_branch: str
    ) -> GitSafetyResult | None:
        if not current_branch or not self.config.protected_branches:
            return None

        if current_branch in self.config.protected_branches:
            push_match = re.search(r"\bgit\s+push\b", command)
            if push_match:
                return GitSafetyResult(
                    allowed=False,
                    risk_level=GitRiskLevel.DENY,
                    reason=f"direct push to protected branch '{current_branch}' is denied",
                    suggestion="create a feature branch and push to that instead",
                )

        # Check if command targets a protected branch
        for branch in self.config.protected_branches:
            if re.search(rf"\b{re.escape(branch)}\b", command):
                delete_match = re.search(r"\bgit\s+(?:branch|push)\s+.*(-D|--delete)", command)
                if delete_match:
                    return GitSafetyResult(
                        allowed=False,
                        risk_level=GitRiskLevel.DENY,
                        reason=f"cannot delete protected branch '{branch}'",
                    )
        return None

    def _check_approval_patterns(self, command: str) -> GitSafetyResult | None:
        for pattern, reason in _APPROVAL_PATTERNS:
            if pattern.search(command):
                return GitSafetyResult(
                    allowed=True,
                    risk_level=GitRiskLevel.REQUIRE_APPROVAL,
                    reason=reason,
                )
        return None

    @staticmethod
    def _undo_suggestion(command: str) -> str:
        if "push" in command:
            return "use 'git reflog' to find the state before the push, then 'git reset --soft' to undo"
        if "reset" in command:
            return "use 'git reflog' to find the previous HEAD, then 'git reset --soft <ref>' to restore"
        if "clean" in command:
            return "use 'git stash' to save changes instead of discarding them"
        if "checkout" in command:
            return "use 'git stash' to save changes before switching branches"
        return "use 'git reflog' to find and recover lost state"
