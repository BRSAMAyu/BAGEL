"""Plugin Registry — discover and register tool plugins.

Tool plugins extend the ACI tool set with custom capabilities.
Each plugin declares its schema, risk level, and permission pattern.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)


@dataclass
class ToolResult:
    success: bool
    output: str = ""
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class ToolPlugin(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def schema(self) -> ToolSchema: ...
    @property
    def risk_level(self) -> str: ...
    @property
    def permission_pattern(self) -> str: ...
    def execute(self, args: dict[str, Any], workspace: str) -> ToolResult: ...


class FunctionPlugin:
    """Wraps a plain function as a ToolPlugin."""

    def __init__(
        self,
        name: str,
        fn: Callable[[dict[str, Any], str], ToolResult],
        description: str = "",
        risk_level: str = "read",
        parameters: dict[str, Any] | None = None,
    ) -> None:
        self._name = name
        self._fn = fn
        self._schema = ToolSchema(
            name=name,
            description=description,
            parameters=parameters or {},
        )
        self._risk_level = risk_level

    @property
    def name(self) -> str:
        return self._name

    @property
    def schema(self) -> ToolSchema:
        return self._schema

    @property
    def risk_level(self) -> str:
        return self._risk_level

    @property
    def permission_pattern(self) -> str:
        return f"plugin:{self._name}"

    def execute(self, args: dict[str, Any], workspace: str) -> ToolResult:
        return self._fn(args, workspace)


class PluginRegistry:
    """Central registry for tool plugins."""

    def __init__(self) -> None:
        self._plugins: dict[str, ToolPlugin] = {}

    def register(self, plugin: ToolPlugin) -> None:
        if plugin.name in self._plugins:
            raise ValueError(f"plugin already registered: {plugin.name}")
        self._plugins[plugin.name] = plugin

    def unregister(self, name: str) -> None:
        self._plugins.pop(name, None)

    def get(self, name: str) -> ToolPlugin | None:
        return self._plugins.get(name)

    def list_plugins(self) -> list[ToolSchema]:
        return [p.schema for p in self._plugins.values()]

    def execute(self, name: str, args: dict[str, Any], workspace: str = ".") -> ToolResult:
        plugin = self._plugins.get(name)
        if plugin is None:
            return ToolResult(success=False, error=f"unknown plugin: {name}")
        if plugin.risk_level == "dangerous":
            return ToolResult(success=False, error=f"plugin '{name}' requires explicit approval")
        return plugin.execute(args, workspace)

    def __contains__(self, name: str) -> bool:
        return name in self._plugins

    def __len__(self) -> int:
        return len(self._plugins)
