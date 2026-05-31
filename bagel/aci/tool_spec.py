"""ToolSpec metadata system for production-grade tool management.

Each tool registered in BAGEL carries structured metadata — read-only flags,
concurrency hints, permission scope — that the runtime uses for safe scheduling,
permission gating, and audit logging.  This module is a pure metadata layer; it
does **not** replace the existing Tool ABC or ToolAugmentedExecutor.
"""
from __future__ import annotations

from typing import Any, Literal

from bagel.schemas.base import StrictBaseModel


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

class ToolSpec(StrictBaseModel):
    """Declarative specification for a single ACI tool.

    Attributes
    ----------
    name:
        Unique identifier matching the Tool.name used at runtime.
    description:
        Human-readable summary shown to the model during tool selection.
    input_schema:
        JSON-Schema-like dict describing the tool's expected arguments.
    output_schema:
        Optional JSON-Schema-like dict describing the tool's return shape.
    read_only:
        True if the tool never mutates filesystem or process state.
    concurrency_safe:
        True if simultaneous invocations from parallel agents are safe.
    idempotent:
        True if calling the tool twice with identical args produces the same
        result and side-effects.
    requires_network:
        True if the tool needs outbound network access.
    modifies_files:
        True if the tool may create, edit, or delete files in the workspace.
    permission_scope:
        Coarse-grained permission category — one of ``workspace``, ``system``,
        ``network``, ``dangerous``.  Used by ``get_tools_by_permission``.
    timeout_s:
        Default wall-clock timeout in seconds for a single invocation.
    """

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None = None
    read_only: bool = True
    concurrency_safe: bool = False
    idempotent: bool = False
    requires_network: bool = False
    modifies_files: bool = False
    permission_scope: Literal["workspace", "system", "network", "dangerous"] = "workspace"
    timeout_s: int = 30


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

TOOL_REGISTRY: dict[str, ToolSpec] = {}


def register_tool(spec: ToolSpec) -> None:
    """Register a ToolSpec in the global registry (idempotent)."""
    TOOL_REGISTRY[spec.name] = spec


# ---------------------------------------------------------------------------
# Permission-based filtering
# ---------------------------------------------------------------------------

def get_tools_by_permission(
    mode: Literal["plan", "build", "auto", "bypass"],
) -> list[ToolSpec]:
    """Return the tools available under *mode*.

    Rules
    -----
    plan:
        Only read-only tools (inspections, searches).
    build:
        All tools except those with ``permission_scope="dangerous"``.
    auto:
        Same as *build* — all except dangerous.
    bypass:
        Every registered tool (no restrictions).
    """
    all_specs = list(TOOL_REGISTRY.values())

    if mode == "plan":
        return [s for s in all_specs if s.read_only]
    if mode in ("build", "auto"):
        return [s for s in all_specs if s.permission_scope != "dangerous"]
    # bypass
    return all_specs


# ---------------------------------------------------------------------------
# Standard BAGEL tool registrations
# ---------------------------------------------------------------------------

def _register_standard_tools() -> None:
    """Populate the registry with built-in BAGEL tool specs."""

    register_tool(ToolSpec(
        name="bash",
        description="Execute a shell command in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run."},
            },
            "required": ["command"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=True,
        permission_scope="workspace",
        timeout_s=30,
    ))

    register_tool(ToolSpec(
        name="read_file",
        description="Read the contents of a file in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file path."},
                "offset": {"type": "integer", "description": "Line offset (0-indexed)."},
                "limit": {"type": "integer", "description": "Max lines to return."},
            },
            "required": ["path"],
        },
        read_only=True,
        concurrency_safe=True,
        idempotent=True,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=10,
    ))

    register_tool(ToolSpec(
        name="write_file",
        description="Create or overwrite a file in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file path."},
                "content": {"type": "string", "description": "File content to write."},
            },
            "required": ["path", "content"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=True,
        requires_network=False,
        modifies_files=True,
        permission_scope="workspace",
        timeout_s=15,
    ))

    register_tool(ToolSpec(
        name="search",
        description="Search the workspace for text patterns or symbols.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Search query / regex."},
                "path": {"type": "string", "description": "Optional directory to scope search."},
            },
            "required": ["pattern"],
        },
        read_only=True,
        concurrency_safe=True,
        idempotent=True,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=15,
    ))

    register_tool(ToolSpec(
        name="git_diff",
        description="Show the current uncommitted changes as a unified diff.",
        input_schema={
            "type": "object",
            "properties": {
                "staged": {"type": "boolean", "description": "Show staged changes only."},
            },
        },
        read_only=True,
        concurrency_safe=True,
        idempotent=False,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=10,
    ))

    register_tool(ToolSpec(
        name="git_apply",
        description="Apply a patch to the workspace using git apply.",
        input_schema={
            "type": "object",
            "properties": {
                "patch": {"type": "string", "description": "Unified diff to apply."},
            },
            "required": ["patch"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=True,
        permission_scope="dangerous",
        timeout_s=15,
    ))


# Auto-register on import so TOOL_REGISTRY is populated when anything imports
# from this module.
_register_standard_tools()
