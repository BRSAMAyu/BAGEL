from __future__ import annotations
import fnmatch
from enum import Enum
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel


class PermissionMode(str, Enum):
    BUILD = "build"  # Read operations allowed, writes require permission
    PLAN = "plan"    # Read-only exploration
    AUTO = "auto"    # Sandbox execution allowed automatically
    BYPASS = "bypass"# Complete auto mode (no checks)


class PermissionRule(BaseModel):
    tool: str
    pattern: str = "**"
    action: Literal["allow", "deny", "ask"]

    def matches(self, tool_name: str, args: dict[str, Any]) -> bool:
        if self.tool != tool_name:
            return False
        if self.pattern == "**" or self.pattern == "*":
            return True

        # Extract targeted field based on tool type
        target = ""
        if tool_name in {"str_replace", "insert", "view"}:
            target = args.get("path") or args.get("file") or ""
        elif tool_name == "run_command":
            target = args.get("command") or ""
        else:
            target = str(args.get("path") or args.get("file") or args.get("command") or "")

        # fnmatch glob matching
        if fnmatch.fnmatch(target, self.pattern):
            return True
        if fnmatch.fnmatch(target.lower(), self.pattern.lower()):
            return True
        # Match basename of file path if it matches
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
    """Manages authorization rules and prompts for ACI tool executions with pattern-matching support."""

    def __init__(self, mode: PermissionMode = PermissionMode.BUILD, rules_path: Path | None = None) -> None:
        self.mode = mode
        self.rules: list[PermissionRule] = list(DEFAULT_RULES)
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
        if self.mode == PermissionMode.BYPASS or self.mode == PermissionMode.AUTO:
            return "allow"
        if self.mode == PermissionMode.PLAN:
            # Plan mode blocks all edits and execution
            if tool_name in {"str_replace", "insert", "run_command"}:
                return "deny"
            return "allow"

        # Check in order (custom rules inserted at front take priority)
        for rule in self.rules:
            if rule.matches(tool_name, args):
                return rule.action

        return "ask"
