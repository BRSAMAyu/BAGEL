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
    """Populate the registry with built-in BAGEL tool specs.

    Tool names must match the ``Tool.name`` attribute in the corresponding
    implementation classes (editing.py, execution.py, repo_analysis.py)
    and the CLI trust domain tool names.
    """

    # ---- File editing tools ----

    register_tool(ToolSpec(
        name="str_replace",
        description="Replace an exact string in a file with a new string.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file path."},
                "old_str": {"type": "string", "description": "Exact string to find."},
                "new_str": {"type": "string", "description": "Replacement string."},
            },
            "required": ["path", "old_str", "new_str"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=True,
        permission_scope="workspace",
        timeout_s=10,
    ))

    register_tool(ToolSpec(
        name="insert",
        description="Insert text at a specific line number in a file.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file path."},
                "line": {"type": "integer", "description": "Line number to insert after (0 = prepend)."},
                "text": {"type": "string", "description": "Text to insert."},
            },
            "required": ["path", "line", "text"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=True,
        permission_scope="workspace",
        timeout_s=10,
    ))

    # ---- File reading / search tools ----

    register_tool(ToolSpec(
        name="view",
        description="Read the contents of a file or directory listing.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative file or directory path."},
                "offset": {"type": "integer", "description": "Line offset (1-indexed)."},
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
        name="search_dir",
        description="Search all files in a directory for a text pattern.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Search query / regex."},
                "path": {"type": "string", "description": "Directory to search in."},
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
        name="search_file",
        description="Search a single file for a text pattern.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Search query / regex."},
                "path": {"type": "string", "description": "File to search in."},
            },
            "required": ["pattern", "path"],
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
        name="find_file",
        description="Find files matching a glob pattern in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Glob pattern (e.g. '**/*.py')."},
                "path": {"type": "string", "description": "Directory to search from."},
            },
            "required": ["pattern"],
        },
        read_only=True,
        concurrency_safe=True,
        idempotent=True,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=10,
    ))

    # ---- Repo analysis tools ----

    register_tool(ToolSpec(
        name="repo_map",
        description="Generate a high-level map of the repository structure.",
        input_schema={
            "type": "object",
            "properties": {
                "max_depth": {"type": "integer", "description": "Maximum directory depth."},
            },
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
        name="get_deps",
        description="Analyze dependencies of a file or symbol.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File to analyze."},
                "symbol": {"type": "string", "description": "Optional symbol name."},
            },
            "required": ["path"],
        },
        read_only=True,
        concurrency_safe=True,
        idempotent=True,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=15,
    ))

    # ---- Execution tools ----

    register_tool(ToolSpec(
        name="run_command",
        description="Execute a shell command in the workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run."},
                "timeout": {"type": "integer", "description": "Timeout in seconds."},
            },
            "required": ["command"],
        },
        read_only=False,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=True,
        permission_scope="workspace",
        timeout_s=60,
    ))

    register_tool(ToolSpec(
        name="run_tests",
        description="Run the project's test suite or specific tests.",
        input_schema={
            "type": "object",
            "properties": {
                "test_name": {"type": "string", "description": "Specific test name or pattern."},
                "args": {"type": "string", "description": "Additional pytest/unittest arguments."},
            },
        },
        read_only=True,
        concurrency_safe=False,
        idempotent=False,
        requires_network=False,
        modifies_files=False,
        permission_scope="workspace",
        timeout_s=120,
    ))

    # ---- Git tools ----

    register_tool(ToolSpec(
        name="bash",
        description="Execute a shell command in the workspace (generic).",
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
