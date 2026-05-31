"""Shared execution context for tool and sandbox permission decisions.

Carries session, run, workspace, and policy information through the
execution path so that every tool call and sandbox command can make
informed permission decisions and record audit events.

Decision chain (in order):
  1. Explicit deny — protected paths, credentials, system directories
  2. Project overrides — .bagel/policy.yaml tool overrides
  3. Tool-specific check — per-tool check_permissions()
  4. Mode default — plan/build/auto/bypass mode rules
  5. Approval cache — previously approved operations for this session
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

# ---------------------------------------------------------------------------
# Protected paths — enforced regardless of mode (even BYPASS)
# ---------------------------------------------------------------------------
_PROTECTED_WRITE_PREFIXES = (
    ".git/",
    ".git\\",
    ".bagel/",
    ".bagel\\",
    ".ssh/",
    ".ssh\\",
    ".aws/",
    ".aws\\",
)

_PROTECTED_WRITE_SUFFIXES = (
    ".env",
    ".env.local",
    ".env.production",
    ".pem",
    ".key",
    ".keystore",
    "credentials.json",
    "credentials.yaml",
    "secrets.yaml",
    "secrets.json",
    ".npmrc",
    ".pypirc",
    "pypi_token",
)

_CREDENTIAL_PATTERNS = re.compile(
    r"(secret|token|password|private.key|api.key|credentials|\.pem|\.keystore)",
    re.IGNORECASE,
)


class PermissionChecker(Protocol):
    """Protocol for permission verification — decoupled from CLI layer."""

    def verify(self, tool_name: str, args: dict[str, Any]) -> str: ...


@dataclass
class ApprovalCache:
    """Session-scoped cache of user-approved operations."""

    _approved: set[str] = field(default_factory=set)

    def check(self, tool_name: str, args: dict[str, Any]) -> bool:
        key = self._make_key(tool_name, args)
        return key in self._approved

    def record(self, tool_name: str, args: dict[str, Any]) -> None:
        key = self._make_key(tool_name, args)
        self._approved.add(key)

    def clear(self) -> None:
        self._approved.clear()

    @staticmethod
    def _make_key(tool_name: str, args: dict[str, Any]) -> str:
        target = ""
        if tool_name in {"str_replace", "insert", "view"}:
            target = args.get("path") or args.get("file") or ""
        elif tool_name == "run_command":
            target = args.get("command") or ""
        else:
            target = str(args.get("path") or args.get("file") or args.get("command") or "")
        return f"{tool_name}:{target}"


@dataclass
class ToolRegistry:
    """Lightweight registry of tool metadata for permission decisions."""

    _tools: dict[str, Any] = field(default_factory=dict)

    def register(self, tool: Any) -> None:
        self._tools[tool.name] = tool

    def is_read_only(self, tool_name: str) -> bool:
        tool = self._tools.get(tool_name)
        if tool is None:
            return True  # unknown tools treated as read-only (safe)
        return getattr(tool, "is_read_only", True)

    def check_permissions(self, tool_name: str, args: dict[str, Any], workspace: Path) -> str | None:
        """Run tool-specific permission check. Returns None if allowed, denial reason if not."""
        tool = self._tools.get(tool_name)
        if tool is None:
            return None
        checker = getattr(tool, "check_permissions", None)
        if checker is None:
            return None
        return checker(args, workspace)


@dataclass
class ExecutionContext:
    """Shared context for tool execution and sandbox operations."""

    session_id: str = ""
    run_id: str = ""
    workspace_root: Path = field(default_factory=Path)
    phase: str = ""
    target_files: list[str] = field(default_factory=list)
    permission_checker: PermissionChecker | None = None
    approval_cache: ApprovalCache = field(default_factory=ApprovalCache)
    tool_registry: ToolRegistry = field(default_factory=ToolRegistry)
    _audit_log: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def for_runtime(
        cls,
        workspace: Path,
        run_id: str = "",
        permission_checker: PermissionChecker | None = None,
    ) -> ExecutionContext:
        if permission_checker is None:
            policy_yaml = workspace / ".bagel" / "policy.yaml"
            if policy_yaml.exists():
                try:
                    from bagel.security.tool_policy import ToolPolicyEngine
                    engine = ToolPolicyEngine.from_workspace(workspace)
                    permission_checker = engine
                except Exception:
                    pass

        return cls(
            session_id=run_id,
            run_id=run_id,
            workspace_root=workspace,
            permission_checker=permission_checker,
        )

    def check_permission(self, tool_name: str, args: dict[str, Any]) -> str:
        """Check permission for a tool call using the full decision chain.

        Returns 'allow', 'deny', or 'ask'.

        Decision chain:
          1. Explicit deny — protected paths, credentials
          2. Tool-specific check_permissions
          3. Delegation to PermissionChecker (mode rules + overrides)
          4. Approval cache
        """
        # --- Layer 1: Protected path deny (always enforced) ---
        deny_reason = self._check_protected_paths(tool_name, args)
        if deny_reason:
            self._record(tool_name, args, "deny", reason=deny_reason)
            return "deny"

        # --- Layer 2: Tool-specific permission check ---
        tool_deny = self.tool_registry.check_permissions(tool_name, args, self.workspace_root)
        if tool_deny:
            self._record(tool_name, args, "deny", reason=tool_deny)
            return "deny"

        # --- Layer 3: Delegate to permission checker ---
        decision = "allow"
        if self.permission_checker is not None:
            decision = self.permission_checker.verify(tool_name, args)

        # --- Layer 4: Approval cache ---
        if decision == "ask" and self.approval_cache.check(tool_name, args):
            decision = "allow"

        self._record(tool_name, args, decision)
        return decision

    def record_approval(self, tool_name: str, args: dict[str, Any]) -> None:
        """Record that the user approved a tool call for this session."""
        self.approval_cache.record(tool_name, args)

    # ---- Protected path checks ----

    # Known read-only tool names that never write to the filesystem
    _READ_ONLY_TOOL_NAMES = frozenset({
        "view", "search_dir", "search_file", "find_file",
        "repo_map", "get_deps", "run_tests",
    })

    def _check_protected_paths(self, tool_name: str, args: dict[str, Any]) -> str | None:
        """Check if the operation targets a protected path. Returns denial reason or None.

        Unknown tools are NOT assumed to be read-only for safety.
        """
        if tool_name in self._READ_ONLY_TOOL_NAMES:
            return None

        # Only skip if the tool is explicitly registered AND confirmed read-only
        if tool_name in self.tool_registry._tools and self.tool_registry.is_read_only(tool_name):
            return None

        target = self._extract_target(tool_name, args)
        if not target:
            return None

        # For file-editing tools, check the path
        if tool_name in {"str_replace", "insert"}:
            path = target.replace("\\", "/")
            for prefix in _PROTECTED_WRITE_PREFIXES:
                if path.startswith(prefix):
                    return f"Protected path: {path} (prefix: {prefix})"
            for suffix in _PROTECTED_WRITE_SUFFIXES:
                if path.endswith(suffix) or path.endswith(suffix + "\"") or path.endswith(suffix + "'"):
                    return f"Protected file: {path} (credential/config file)"
            if _CREDENTIAL_PATTERNS.search(path):
                return f"Protected file: {path} (matches credential pattern)"

        # For run_command, check if the command touches protected paths
        if tool_name == "run_command":
            cmd = target.lower()
            for prefix in (".git/", ".git\\", ".bagel/", ".bagel\\"):
                if prefix in cmd:
                    return f"Command targets protected path: {prefix}"
            # Block commands that could steal credentials
            dangerous_patterns = (
                "cat .env", "cat ~/.ssh", "cat ~/.aws",
                "printenv", "env | grep", "export ",
                "scp ~/.ssh", "rsync ~/.ssh",
                "curl.*\\.env", "wget.*\\.env",
            )
            for pat in dangerous_patterns:
                if re.search(pat, cmd):
                    return f"Command may expose credentials: blocked by safety policy"

        return None

    @staticmethod
    def _extract_target(tool_name: str, args: dict[str, Any]) -> str:
        if tool_name in {"str_replace", "insert", "view"}:
            return args.get("path") or args.get("file") or ""
        if tool_name == "run_command":
            return args.get("command") or ""
        return str(args.get("path") or args.get("file") or args.get("command") or "")

    def _record(
        self,
        tool_name: str,
        args: dict[str, Any],
        decision: str,
        reason: str = "",
    ) -> None:
        self._audit_log.append({
            "tool": tool_name,
            "args_keys": list(args.keys()),
            "decision": decision,
            "reason": reason,
            "phase": self.phase,
            "session_id": self.session_id,
        })

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit_log)

    def denied_log(self) -> list[dict[str, Any]]:
        return [e for e in self._audit_log if e["decision"] == "deny"]
