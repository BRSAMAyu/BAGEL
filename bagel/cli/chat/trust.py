"""Trust Domain — permission model that doesn't interrupt users.

Users configure trust once at project init, then Autopilot runs uninterrupted.
Security comes from shadow branches + auto-rollback, not permission prompts.
"""
from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class TrustRule:
    tool: str          # tool name pattern ("view", "str_replace", "*")
    scope: str         # file path pattern ("src/**", "**")
    operations: list[str] = field(default_factory=lambda: ["read", "write", "execute"])
    policy: str = "ask"  # "allow", "deny", "ask", "shadow"

    def matches(self, tool: str, path: str) -> bool:
        if self.tool != "*" and not fnmatch.fnmatch(tool, self.tool):
            return False
        if self.scope == "**":
            return True
        return fnmatch.fnmatch(path, self.scope)


# Default trust rules — safe for most projects
DEFAULT_TRUST_RULES = [
    TrustRule(tool="view", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="search_dir", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="search_file", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="find_file", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="repo_map", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="get_deps", scope="**", operations=["read"], policy="allow"),
    TrustRule(tool="str_replace", scope="**", operations=["write"], policy="shadow"),
    TrustRule(tool="insert", scope="**", operations=["write"], policy="shadow"),
    TrustRule(tool="run_tests", scope="**", operations=["execute"], policy="shadow"),
    TrustRule(tool="run_command", scope="**", operations=["execute"], policy="shadow"),
]


class TrustDomain:
    """Permission model for Autopilot: trust domains, not permission prompts.

    Three layers:
    1. Project reads → always allow (no risk)
    2. Project writes → shadow branch (safe, isolated)
    3. External/dangerous → deny unless whitelisted
    """

    def __init__(self, rules: list[TrustRule] | None = None) -> None:
        self._rules = rules if rules is not None else list(DEFAULT_TRUST_RULES)
        self._network_whitelist: set[str] = set()

    @classmethod
    def from_config(cls, config_path: Path) -> TrustDomain:
        if not config_path.exists():
            return cls()
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        rules = []
        for domain in data.get("trust_domains", []):
            for op in domain.get("operations", []):
                rules.append(TrustRule(
                    tool=domain.get("tool", "*"),
                    scope=domain.get("scope", "**"),
                    operations=[op],
                    policy=domain.get("policy", "ask"),
                ))
        domain = cls(rules)
        domain._network_whitelist = set(data.get("network_whitelist", []))
        return domain

    def verify(self, tool: str, path: str = "") -> str:
        """Check permission for a tool + path combination.

        Returns: "allow", "deny", "ask", "shadow"
        """
        for rule in self._rules:
            if rule.matches(tool, path):
                return rule.policy
        # Default: shadow for known tools, ask for unknown
        known_tools = {"view", "search_dir", "search_file", "find_file", "repo_map",
                       "get_deps", "str_replace", "insert", "run_tests", "run_command"}
        if tool in known_tools:
            return "shadow"
        return "ask"

    def is_network_allowed(self, host: str) -> bool:
        for pattern in self._network_whitelist:
            if fnmatch.fnmatch(host, pattern):
                return True
        return False

    def save_default_config(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        config = {
            "trust_domains": [
                {"tool": "view", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "search_dir", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "search_file", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "find_file", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "repo_map", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "get_deps", "scope": "**", "operations": ["read"], "policy": "allow"},
                {"tool": "str_replace", "scope": "**", "operations": ["write"], "policy": "shadow"},
                {"tool": "insert", "scope": "**", "operations": ["write"], "policy": "shadow"},
                {"tool": "run_tests", "scope": "**", "operations": ["execute"], "policy": "shadow"},
                {"tool": "run_command", "scope": "**", "operations": ["execute"], "policy": "shadow"},
            ],
            "network_whitelist": [
                "pypi.org",
                "registry.npmjs.org",
                "api.github.com",
            ],
        }
        path.write_text(yaml.safe_dump(config, sort_keys=True), encoding="utf-8")
