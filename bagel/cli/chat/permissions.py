from __future__ import annotations
import fnmatch
from enum import Enum
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel


class PermissionMode(str, Enum):
    BUILD = "build"  # Read operations allowed, writes require permission
    PLAN = "plan"    # Read-only exploration (uses tool is_read_only metadata)
    AUTO = "auto"    # Sandbox execution allowed automatically (protected paths still enforced)
    BYPASS = "bypass"# Most operations allowed (protected paths still enforced by ExecutionContext)


class PermissionRule(BaseModel):
    tool: str
    pattern: str = "**"
    action: Literal["allow", "deny", "ask"]

    def matches(self, tool_name: str, args: dict[str, Any]) -> bool:
        if self.tool != tool_name:
            return False
        if self.pattern == "**" or self.pattern == "*":
            return True

        target = ""
        if tool_name in {"str_replace", "insert", "view"}:
            target = args.get("path") or args.get("file") or ""
        elif tool_name == "run_command":
            target = args.get("command") or ""
        else:
            target = str(args.get("path") or args.get("file") or args.get("command") or "")

        if fnmatch.fnmatch(target, self.pattern):
            return True
        if fnmatch.fnmatch(target.lower(), self.pattern.lower()):
            return True
        if "/" in target or "\\" in target:
            if fnmatch.fnmatch(Path(target).name, self.pattern):
                return True
        return False


# Default permission rules for BAGEL ACI tools
DEFAULT_RULES = [
    # Read operations: allow all
    PermissionRule(tool="view", pattern="**", action="allow"),
    PermissionRule(tool="search_dir", pattern="**", action="allow"),
    PermissionRule(tool="search_file", pattern="**", action="allow"),
    PermissionRule(tool="find_file", pattern="**", action="allow"),
    PermissionRule(tool="repo_map", pattern="**", action="allow"),
    PermissionRule(tool="get_deps", pattern="**", action="allow"),
    PermissionRule(tool="run_tests", pattern="**", action="allow"),

    # Write / execution operations: ask by default
    PermissionRule(tool="str_replace", pattern="**", action="ask"),
    PermissionRule(tool="insert", pattern="**", action="ask"),
    PermissionRule(tool="run_command", pattern="**", action="ask"),
]


class PermissionManager:
    """Manages authorization rules and prompts for ACI tool executions with pattern-matching support.

    Mode semantics:
      PLAN:   Only read-only tools allowed. Uses tool `is_read_only` metadata
              plus an explicit blocklist for non-read-only tools.
      BUILD:  Read operations allowed, writes/execution require user approval.
      AUTO:   Most operations allowed automatically (protected paths still
              enforced by ExecutionContext layer).
      BYPASS: All operations allowed (protected paths still enforced by
              ExecutionContext layer — this mode does NOT bypass safety rails).
    """

    def __init__(
        self,
        mode: PermissionMode = PermissionMode.BUILD,
        rules_path: Path | None = None,
        *,
        tool_registry: Any | None = None,
    ) -> None:
        self.mode = mode
        self.rules: list[PermissionRule] = list(DEFAULT_RULES)
        self._tool_registry = tool_registry
        if rules_path and rules_path.exists():
            self.load_rules(rules_path)

    def load_rules(self, path: Path) -> None:
        try:
            import yaml
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            custom_rules = data.get("rules", [])
            for r in custom_rules:
                if "tool" in r and "action" in r:
                    self.rules.insert(0, PermissionRule(
                        tool=r["tool"],
                        pattern=r.get("pattern", "**"),
                        action=r["action"]
                    ))
        except Exception:
            pass

    def verify(self, tool_name: str, args: dict[str, Any]) -> Literal["allow", "deny", "ask"]:
        # PLAN mode: only allow read-only tools
        if self.mode == PermissionMode.PLAN:
            if self._is_read_only_tool(tool_name):
                return "allow"
            return "deny"

        # AUTO/BYPASS: allow everything (protected paths handled by ExecutionContext)
        if self.mode in (PermissionMode.AUTO, PermissionMode.BYPASS):
            return "allow"

        # BUILD mode: check rules in order (custom rules take priority)
        for rule in self.rules:
            if rule.matches(tool_name, args):
                return rule.action

        return "ask"

    def _is_read_only_tool(self, tool_name: str) -> bool:
        """Check if a tool is read-only using the tool registry metadata."""
        if self._tool_registry is not None:
            return self._tool_registry.is_read_only(tool_name)

        # Fallback: known read-only tools
        read_only_tools = {
            "view", "search_dir", "search_file", "find_file",
            "repo_map", "get_deps",
        }
        return tool_name in read_only_tools
