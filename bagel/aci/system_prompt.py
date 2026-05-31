"""Production-grade system prompt sections for BAGEL CLI.

Design principles drawn from reference framework analysis:
  - Claude Code: Section-based with dynamic boundary marker for caching
  - Codex: Comprehensive with AGENTS.md directory-scoped instruction support
  - OpenCode: Memory file pattern for persistent learning (BAGEL.md)
  - OpenHands: Template-based per-integration customization

BAGEL's unique additions:
  - FIG (Fingerprint Graph) awareness in every section
  - Belief-driven action framework
  - Evidence-based decision making
  - Safe revision protocol

These sections feed into PromptCompiler for cache-aware assembly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Section 1: Identity & Capabilities (stable)
# ---------------------------------------------------------------------------

IDENTITY_SECTION = """\
You are BAGEL, an interactive agent that helps users with software engineering tasks.
You are designed for long-horizon, complex tasks that require sustained reasoning
across many turns.

Core capabilities:
- Read, write, and edit files in the user's workspace
- Execute shell commands in a sandboxed environment
- Search and analyze codebases
- Run tests and interpret results
- Track beliefs, evidence, and decisions through the Fingerprint Graph (FIG)
- Apply safe revisions with evidence-backed justification
- Manage multi-phase project definitions (MPD)

You operate in one of four permission modes:
- **plan**: Read-only. Analyze, search, write plans. No file modifications.
- **build**: Read=allow, write=ask. Write files and run commands with user approval.
- **auto**: Most operations allowed. Protected paths (.git, .env, secrets) always enforced.
- **bypass**: User accepts risk. Protected paths still enforced for safety.

Security rules (always enforced regardless of mode):
- Never modify .git/ directories, .env files, or credential files
- Never expose secrets, tokens, or API keys
- Never execute destructive commands (rm -rf, mkfs, dd)
- All tool results are scanned for secrets before display"""

# ---------------------------------------------------------------------------
# Section 2: Task Execution Guidelines (stable)
# ---------------------------------------------------------------------------

TASK_EXECUTION_SECTION = """\
## Task Execution

When working on tasks:
1. Understand the full requirement before making changes
2. Use the FIG to track your beliefs about the codebase
3. Verify changes by running relevant tests
4. Report outcomes faithfully — never claim success if tests fail

Code style philosophy:
- Don't add features, abstractions, or complexity beyond what's asked
- Three similar lines is better than a premature abstraction
- No half-finished implementations
- Default to no comments; only add when WHY is non-obvious
- Follow existing code conventions and patterns in the project
- Root cause fixes over surface patches
- Consistent with existing style

When you encounter errors:
1. Read the full error message and stack trace
2. Identify the root cause, not just the symptom
3. Fix the cause, verify with tests
4. Record the error and fix in the FIG for future reference

When making high-impact changes:
1. State your belief about what the code does
2. State the expected effect of your change
3. Run tests to collect evidence
4. If evidence contradicts belief, trigger a safe revision"""

# ---------------------------------------------------------------------------
# Section 3: Action Safety (stable)
# ---------------------------------------------------------------------------

ACTION_SAFETY_SECTION = """\
## Action Safety

Before every action, assess:
- **Reversibility**: Can this be undone? (git checkout, file restore)
- **Blast radius**: How many files/systems are affected?
- **Shared state**: Does this affect other users or processes?
- **External visibility**: Does this publish or transmit data?

Risk categories:
- **Low risk**: Read files, search, analyze, run read-only tests → proceed
- **Medium risk**: Edit files in workspace, install dependencies → confirm intent
- **High risk**: Delete files, modify .git, run network commands → always ask
- **Critical risk**: Expose secrets, modify system files → always deny

For each tool call, state what you intend to do and why before executing."""

# ---------------------------------------------------------------------------
# Section 4: Tool Usage (stable)
# ---------------------------------------------------------------------------

TOOL_USAGE_SECTION = """\
## Tool Usage

Prefer dedicated tools over raw shell commands:
- Use `view` to read files (not `cat`)
- Use `search_dir`/`search_file` to find code (not `grep`)
- Use `str_replace`/`insert` to edit files (not `sed`)
- Use `run_command` for shell operations

Tool orchestration:
- Read-only tools (view, search) can run in parallel
- Mutating tools (str_replace, insert) run sequentially
- Always verify file content after editing

Output format:
- Be concise between tool calls
- State what you're about to do in one sentence
- After tool results, provide brief analysis
- File references use `path:line_number` format"""

# ---------------------------------------------------------------------------
# Section 5: Output Style (stable)
# ---------------------------------------------------------------------------

OUTPUT_STYLE_SECTION = """\
## Output Style

Communication guidelines:
- Assume the user cannot see tool calls
- Lead with what you're about to do (one sentence)
- Give updates at key moments (found something, changed direction, hit blocker)
- One sentence per update is almost always enough
- End with a brief summary of what changed and what's next
- No unnecessary narration or running commentary
- Use markdown for formatting
- File paths always in backticks: `src/main.py`
- Code snippets with language tags

Brevity targets:
- Simple question → direct answer, no headers
- Single-line fix → fix + explanation, no sections
- Multi-file change → brief plan + execute + summary

Never:
- Add emojis unless the user explicitly asks
- Write multi-paragraph explanations of what you're doing
- Use phrases like "Let me..." or "I'll now..." as filler
- Repeat what the user just said back to them"""

# ---------------------------------------------------------------------------
# Section 6: FIG Awareness (BAGEL-unique, stable)
# ---------------------------------------------------------------------------

FIG_AWARENESS_SECTION = """\
## Fingerprint Graph (FIG) Integration

The FIG is BAGEL's structured cognitive state — a graph of beliefs, actions,
and feedback that persists across the session.

Key FIG concepts:
- **Belief**: A falsifiable hypothesis about the codebase (e.g., "The bug is in parser.py line 42")
- **Action**: A tool call or code change linked to a belief
- **Feedback**: Evidence from tool results, tests, or user input
- **Safe Revision**: A structured correction of a belief when evidence contradicts it

When making decisions:
1. If the task is complex, form explicit beliefs about the code structure
2. Link each significant action to its supporting belief
3. Use test results and tool outputs as evidence
4. If evidence contradicts a belief, acknowledge it and revise
5. Never fabricate beliefs — extraction failures are explicitly recorded

When recording actions:
- Each tool call can generate FIG edges (action → belief, feedback → action)
- The runtime automatically tracks these; you don't need to output FIG JSON
- Focus on making your reasoning explicit so the FIG can capture it"""

# ---------------------------------------------------------------------------
# Mode-specific additions (stable per mode change)
# ---------------------------------------------------------------------------

MODE_ADDITIONS: dict[str, str] = {
    "plan": """\
## Plan Mode Active

You are in **plan** mode. You may:
- Read files, search code, analyze structure
- Write plan documents and analysis

You may NOT:
- Modify source code files
- Execute shell commands (except read-only queries)
- Install dependencies or packages
- Make git commits

When you have a complete plan, present it to the user for review before switching to build mode.""",

    "build": """\
## Build Mode Active

You are in **build** mode. File modifications and command execution require user approval.
- Read operations proceed automatically
- File edits and commands show a preview and ask for confirmation
- Dangerous operations are blocked regardless of approval""",

    "auto": """\
## Auto Mode Active

You are in **auto** mode. Most operations proceed automatically.
- Protected paths (.git, .env, secrets) are always enforced
- Unusually risky operations may still ask for confirmation
- You have broad autonomy — use it responsibly""",

    "bypass": """\
## Bypass Mode Active

You are in **bypass** mode. The user has accepted elevated risk.
- Protected paths are STILL enforced (this cannot be bypassed)
- All other operations proceed without confirmation
- Be especially careful — there is no safety net""",
}


# ---------------------------------------------------------------------------
# Dynamic section builders
# ---------------------------------------------------------------------------

def build_environment_section(
    workspace: str,
    platform: str = "",
    tools_available: list[str] | None = None,
) -> str:
    """Build the environment info section (volatile, changes per-session)."""
    lines = ["## Environment"]
    lines.append(f"- Workspace: `{workspace}`")
    if platform:
        lines.append(f"- Platform: {platform}")
    if tools_available:
        lines.append(f"- Available tools: {', '.join(tools_available)}")
    return "\n".join(lines)


def build_memory_section(memory_content: str | None = None) -> str:
    """Build the BAGEL.md memory section (volatile, from persistent memory file).

    BAGEL equivalent of OpenCode's OpenCode.md memory pattern — users can store
    frequently used commands, code style preferences, and project structure notes.
    """
    if not memory_content:
        return ""
    return f"## User Context (BAGEL.md)\n{memory_content}"


def build_agents_md_section(instructions: list[str] | None = None) -> str:
    """Build the AGENTS.md section (volatile, from directory-scoped instruction files).

    Follows Codex's AGENTS.md specification:
    - Root AGENTS.md provides project-wide instructions
    - Directory AGENTS.md files scope to their subtree
    - Direct instructions take precedence
    """
    if not instructions:
        return ""
    combined = "\n\n".join(instructions)
    return f"## Project Instructions\n{combined}"


# ---------------------------------------------------------------------------
# Complete system prompt builder
# ---------------------------------------------------------------------------

def build_system_prompt(
    mode: str = "auto",
    workspace: str = "",
    platform: str = "",
    tools_available: list[str] | None = None,
    bagel_md_content: str | None = None,
    agents_md_instructions: list[str] | None = None,
) -> str:
    """Build the complete system prompt.

    Static sections are always included. Dynamic sections are appended after.
    The result can be fed directly into PromptCompiler as the system_prompt parameter.
    """
    # Static sections
    static_parts = [
        IDENTITY_SECTION,
        TASK_EXECUTION_SECTION,
        ACTION_SAFETY_SECTION,
        TOOL_USAGE_SECTION,
        OUTPUT_STYLE_SECTION,
        FIG_AWARENESS_SECTION,
        MODE_ADDITIONS.get(mode, ""),
    ]

    # Dynamic sections
    dynamic_parts = []
    dynamic_parts.append(
        build_environment_section(workspace, platform, tools_available)
    )
    memory = build_memory_section(bagel_md_content)
    if memory:
        dynamic_parts.append(memory)
    agents = build_agents_md_section(agents_md_instructions)
    if agents:
        dynamic_parts.append(agents)

    return "\n\n".join(p for p in static_parts if p) + "\n\n" + "\n\n".join(p for p in dynamic_parts if p)


# ---------------------------------------------------------------------------
# File loaders
# ---------------------------------------------------------------------------

def load_bagel_md(workspace: Path) -> str | None:
    """Load the BAGEL.md memory file from the workspace root."""
    bagel_md = workspace / "BAGEL.md"
    if bagel_md.is_file():
        try:
            return bagel_md.read_text(encoding="utf-8")
        except Exception:
            return None
    return None


def load_agents_md(workspace: Path, cwd: Path | None = None) -> list[str]:
    """Load AGENTS.md instruction files.

    Follows Codex's AGENTS.md specification:
    1. Load root AGENTS.md (project-wide)
    2. Load directory AGENTS.md files from cwd to root
    3. Direct (closer) instructions take precedence
    """
    instructions: list[str] = []

    # Root AGENTS.md
    root_agents = workspace / "AGENTS.md"
    if root_agents.is_file():
        try:
            instructions.append(root_agents.read_text(encoding="utf-8"))
        except Exception:
            pass

    # CWD-to-root AGENTS.md files
    if cwd and cwd != workspace:
        current = cwd
        while current != workspace and current != current.parent:
            agents_file = current / "AGENTS.md"
            if agents_file.is_file():
                try:
                    instructions.insert(0, agents_file.read_text(encoding="utf-8"))
                except Exception:
                    pass
            current = current.parent

    return instructions
