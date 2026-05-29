"""Shared execution context for tool and sandbox permission decisions.

Carries session, run, workspace, and policy information through the
execution path so that every tool call and sandbox command can make
informed permission decisions and record audit events.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


class PermissionChecker(Protocol):
    """Protocol for permission verification — decoupled from CLI layer."""

    def verify(self, tool_name: str, args: dict[str, Any]) -> str: ...


@dataclass
class ExecutionContext:
    """Shared context for tool execution and sandbox operations."""

    session_id: str = ""
    run_id: str = ""
    workspace_root: Path = field(default_factory=Path)
    phase: str = ""
    target_files: list[str] = field(default_factory=list)
    permission_checker: PermissionChecker | None = None
    _audit_log: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def for_runtime(
        cls,
        workspace: Path,
        run_id: str = "",
        permission_checker: PermissionChecker | None = None,
    ) -> ExecutionContext:
        # Auto-create ToolPolicyEngine from .bagel/policy.yaml if present,
        # unless the caller already supplied a permission_checker.
        if permission_checker is None:
            policy_yaml = workspace / ".bagel" / "policy.yaml"
            if policy_yaml.exists():
                try:
                    from bagel.security.tool_policy import ToolPolicyEngine
                    engine = ToolPolicyEngine.from_workspace(workspace)
                    permission_checker = engine
                except Exception:
                    pass  # fallback: no checker

        return cls(
            session_id=run_id,
            run_id=run_id,
            workspace_root=workspace,
            permission_checker=permission_checker,
        )

    def check_permission(self, tool_name: str, args: dict[str, Any]) -> str:
        """Check permission for a tool call. Returns 'allow', 'deny', or 'ask'.

        Records the decision in the audit log.
        """
        decision = "allow"
        if self.permission_checker is not None:
            decision = self.permission_checker.verify(tool_name, args)

        self._audit_log.append({
            "tool": tool_name,
            "args_keys": list(args.keys()),
            "decision": decision,
            "phase": self.phase,
            "session_id": self.session_id,
        })
        return decision

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit_log)

    def denied_log(self) -> list[dict[str, Any]]:
        return [e for e in self._audit_log if e["decision"] == "deny"]
