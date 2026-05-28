from __future__ import annotations

from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel


class PermissionMode(str, Enum):
    BUILD = "build"  # Read operations allowed, writes require permission
    PLAN = "plan"    # Read-only exploration
    AUTO = "auto"    # Sandbox execution allowed automatically
    BYPASS = "bypass"# Complete auto mode


class PermissionRule(BaseModel):
    tool: str
    action: Literal["allow", "deny", "ask"]


class PermissionManager:
    """Manages authorization rules and prompts for ACI tool executions."""

    def __init__(self, mode: PermissionMode = PermissionMode.BUILD) -> None:
        self.mode = mode
        self.rules: list[PermissionRule] = [
            PermissionRule(tool="view", action="allow"),
            PermissionRule(tool="search_dir", action="allow"),
            PermissionRule(tool="search_file", action="allow"),
            PermissionRule(tool="find_file", action="allow"),
            PermissionRule(tool="repo_map", action="allow"),
            PermissionRule(tool="get_deps", action="allow"),
            PermissionRule(tool="run_tests", action="allow"),
            PermissionRule(tool="str_replace", action="ask"),
            PermissionRule(tool="insert", action="ask"),
            PermissionRule(tool="run_command", action="ask"),
        ]

    def verify(self, tool_name: str, args: dict[str, Any]) -> Literal["allow", "deny", "ask"]:
        if self.mode == PermissionMode.BYPASS or self.mode == PermissionMode.AUTO:
            return "allow"
        if self.mode == PermissionMode.PLAN:
            # Plan mode blocks all edits
            if tool_name in {"str_replace", "insert", "run_command"}:
                return "deny"
            return "allow"

        # Find matching rule
        for rule in self.rules:
            if rule.tool == tool_name:
                return rule.action
        return "ask"
