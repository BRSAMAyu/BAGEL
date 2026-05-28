"""Unified Tool Policy Engine — single entry-point for all permission decisions.

Consolidates the fragmented permission model:
  - PermissionManager  (CLI allow/ask/deny)
  - TrustDomain        (autopilot allow/shadow/ask)
  - LocalSandbox blocklist/whitelist
  - project-level .bagel/policy.yaml overrides

This module must NOT import from ``bagel.cli`` to avoid circular dependencies.
"""
from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml

from bagel.schemas.base import StrictBaseModel


# ---------------------------------------------------------------------------
# Domain models
# ---------------------------------------------------------------------------

class ExecutionMode(StrEnum):
    """Which permission backend to delegate to."""
    CLI = "cli"
    AUTOPILOT = "autopilot"


class PolicyDecision(StrictBaseModel):
    """Result of a policy check — rich enough for audit logging."""
    allowed: bool
    action: Literal["allow", "deny", "ask", "shadow"]
    reason: str = ""
    audit_required: bool = False


class PolicyToolOverride(StrictBaseModel):
    """A single tool-level override loaded from policy.yaml."""
    tool: str
    pattern: str = "**"
    action: Literal["allow", "deny", "ask", "shadow"]
    reason: str = ""


class PolicyConfig(StrictBaseModel):
    """Top-level structure for ``.bagel/policy.yaml``."""
    mode: ExecutionMode = ExecutionMode.CLI
    tool_overrides: list[PolicyToolOverride] = []
    blocked_commands: list[str] = []
    allowed_commands: list[str] = []


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

class ToolPolicyEngine:
    """Unified policy engine — delegates to the correct backend and applies
    project-level overrides on top.

    Usage::

        engine = ToolPolicyEngine.from_workspace(workspace_path)
        decision = engine.check_tool("str_replace", {"path": "src/foo.py"})
        if decision.allowed:
            ...
    """

    def __init__(
        self,
        mode: ExecutionMode = ExecutionMode.CLI,
        *,
        policy_config: PolicyConfig | None = None,
        permission_manager: Any | None = None,
        trust_domain: Any | None = None,
        blocked_commands: frozenset[str] | None = None,
        allowed_commands: frozenset[str] | None = None,
    ) -> None:
        self.mode = mode
        self._config = policy_config or PolicyConfig()
        self._pm = permission_manager
        self._td = trust_domain
        self._blocked_commands = blocked_commands or frozenset()
        self._allowed_commands = allowed_commands or frozenset()

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_workspace(
        cls,
        workspace: Path,
        *,
        mode: ExecutionMode | None = None,
        permission_manager: Any | None = None,
        trust_domain: Any | None = None,
    ) -> ToolPolicyEngine:
        """Create an engine, loading ``.bagel/policy.yaml`` if present."""
        policy_path = workspace / ".bagel" / "policy.yaml"
        config = PolicyConfig()
        if policy_path.exists():
            try:
                data = yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}
                config = PolicyConfig(
                    mode=data.get("mode", ExecutionMode.CLI),
                    tool_overrides=[
                        PolicyToolOverride(**r) for r in data.get("tool_overrides", [])
                    ],
                    blocked_commands=data.get("blocked_commands", []),
                    allowed_commands=data.get("allowed_commands", []),
                )
            except Exception:
                pass  # malformed config -> use defaults

        effective_mode = mode or config.mode
        return cls(
            mode=effective_mode,
            policy_config=config,
            permission_manager=permission_manager,
            trust_domain=trust_domain,
            blocked_commands=frozenset(config.blocked_commands),
            allowed_commands=frozenset(config.allowed_commands),
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def check_tool(self, tool_name: str, args: dict[str, Any]) -> PolicyDecision:
        """Check whether *tool_name* with *args* is permitted.

        Project-level overrides take priority; otherwise the engine delegates
        to PermissionManager (CLI mode) or TrustDomain (autopilot mode).
        """
        # 1. Project-level overrides (highest priority)
        for override in self._config.tool_overrides:
            if override.tool == tool_name:
                # Match against path/command if pattern is specific
                target = self._extract_target(tool_name, args)
                if self._pattern_matches(target, override.pattern):
                    return PolicyDecision(
                        allowed=override.action == "allow",
                        action=override.action,
                        reason=override.reason or f"policy.yaml override for {tool_name}",
                        audit_required=override.action in ("deny", "shadow"),
                    )

        # 2. Delegate to backend
        if self.mode == ExecutionMode.AUTOPILOT:
            return self._check_autopilot(tool_name, args)
        return self._check_cli(tool_name, args)

    def check_command(self, command: str) -> PolicyDecision:
        """Check a shell command against blocklist / allowed-list.

        This complements ``check_tool`` for the ``run_command`` tool — the
        sandbox has its own validation but the policy engine can short-circuit
        before execution reaches the sandbox.
        """
        if not command.strip():
            return PolicyDecision(allowed=False, action="deny", reason="empty command")

        import shlex
        import re
        
        # Split into segments by shell operators to catch chained bypasses
        operators = r"\s*(?:&&|\|\||;|\||&)\s*"
        cmds = re.split(operators, command)
        
        for cmd in cmds:
            if not cmd.strip():
                continue
            try:
                parts = shlex.split(cmd)
            except ValueError:
                parts = cmd.split()
            if not parts:
                continue
            executable = Path(parts[0]).name
            
            # Blocklist check
            if self._blocked_commands and executable in self._blocked_commands:
                return PolicyDecision(
                    allowed=False, action="deny",
                    reason=f"command segment {executable!r} blocked by policy",
                    audit_required=True,
                )
            
            # Allowed-list check
            if self._allowed_commands and executable not in self._allowed_commands:
                return PolicyDecision(
                    allowed=False, action="deny",
                    reason=f"command segment {executable!r} not in allowed list",
                    audit_required=True,
                )

        if self._allowed_commands:
            return PolicyDecision(
                allowed=True,
                action="allow",
                reason="all command segments in allowed list",
                audit_required=False,
            )

        return self.check_tool("run_command", {"command": command})

    # ------------------------------------------------------------------
    # Implements PermissionChecker protocol
    # ------------------------------------------------------------------

    def verify(self, tool_name: str, args: dict[str, Any]) -> str:
        """Compatibility shim for the ``PermissionChecker`` protocol."""
        decision = self.check_tool(tool_name, args)
        return decision.action

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _check_cli(self, tool_name: str, args: dict[str, Any]) -> PolicyDecision:
        if self._pm is not None:
            action = self._pm.verify(tool_name, args)
        else:
            action = "ask"  # safe default when no backend configured
        return PolicyDecision(
            allowed=action == "allow",
            action=action,
            reason=f"CLI PermissionManager decision: {action}",
            audit_required=action in ("deny", "ask"),
        )

    def _check_autopilot(self, tool_name: str, args: dict[str, Any]) -> PolicyDecision:
        target = self._extract_target(tool_name, args)
        if self._td is not None:
            action = self._td.verify(tool_name, target)
        else:
            action = "shadow"  # safe default for autopilot
        return PolicyDecision(
            allowed=action in ("allow", "shadow"),
            action=action,
            reason=f"TrustDomain decision: {action}",
            audit_required=action == "shadow",
        )

    @staticmethod
    def _extract_target(tool_name: str, args: dict[str, Any]) -> str:
        if tool_name in {"str_replace", "insert", "view"}:
            return args.get("path") or args.get("file") or ""
        if tool_name == "run_command":
            return args.get("command") or ""
        return str(args.get("path") or args.get("file") or args.get("command") or "")

    @staticmethod
    def _pattern_matches(target: str, pattern: str) -> bool:
        import fnmatch
        if pattern in ("**", "*"):
            return True
        return fnmatch.fnmatch(target, pattern)
