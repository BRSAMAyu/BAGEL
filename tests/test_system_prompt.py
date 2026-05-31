"""Tests for the production system prompt builder."""
import pytest

from bagel.aci.system_prompt import (
    IDENTITY_SECTION,
    TASK_EXECUTION_SECTION,
    ACTION_SAFETY_SECTION,
    TOOL_USAGE_SECTION,
    OUTPUT_STYLE_SECTION,
    FIG_AWARENESS_SECTION,
    MODE_ADDITIONS,
    build_environment_section,
    build_memory_section,
    build_agents_md_section,
    build_system_prompt,
    load_bagel_md,
    load_agents_md,
)
from pathlib import Path


# ---------------------------------------------------------------------------
# Static section content
# ---------------------------------------------------------------------------

class TestStaticSections:
    def test_identity_section_content(self):
        assert "BAGEL" in IDENTITY_SECTION
        assert "permission" in IDENTITY_SECTION.lower()
        assert "plan" in IDENTITY_SECTION
        assert "build" in IDENTITY_SECTION
        assert "auto" in IDENTITY_SECTION
        assert "bypass" in IDENTITY_SECTION

    def test_task_execution_section_content(self):
        assert "FIG" in TASK_EXECUTION_SECTION
        assert "test" in TASK_EXECUTION_SECTION.lower()

    def test_action_safety_section_content(self):
        assert "Reversibility" in ACTION_SAFETY_SECTION
        assert "Blast radius" in ACTION_SAFETY_SECTION
        assert "Low risk" in ACTION_SAFETY_SECTION

    def test_tool_usage_section_content(self):
        assert "view" in TOOL_USAGE_SECTION
        assert "search" in TOOL_USAGE_SECTION
        assert "str_replace" in TOOL_USAGE_SECTION

    def test_output_style_section_content(self):
        assert "markdown" in OUTPUT_STYLE_SECTION
        assert "Brevity" in OUTPUT_STYLE_SECTION

    def test_fig_awareness_section_content(self):
        assert "Belief" in FIG_AWARENESS_SECTION
        assert "Action" in FIG_AWARENESS_SECTION
        assert "Feedback" in FIG_AWARENESS_SECTION
        assert "Safe Revision" in FIG_AWARENESS_SECTION

    def test_all_sections_are_nonempty(self):
        for section in [
            IDENTITY_SECTION,
            TASK_EXECUTION_SECTION,
            ACTION_SAFETY_SECTION,
            TOOL_USAGE_SECTION,
            OUTPUT_STYLE_SECTION,
            FIG_AWARENESS_SECTION,
        ]:
            assert len(section.strip()) > 50


# ---------------------------------------------------------------------------
# Mode additions
# ---------------------------------------------------------------------------

class TestModeAdditions:
    def test_all_modes_present(self):
        for mode in ("plan", "build", "auto", "bypass"):
            assert mode in MODE_ADDITIONS

    def test_plan_mode_restrictions(self):
        content = MODE_ADDITIONS["plan"]
        assert "NOT" in content
        assert "read" in content.lower()

    def test_build_mode_approval(self):
        content = MODE_ADDITIONS["build"]
        assert "approval" in content.lower()

    def test_auto_mode_autonomy(self):
        content = MODE_ADDITIONS["auto"]
        assert "autonomy" in content.lower()

    def test_bypass_mode_warning(self):
        content = MODE_ADDITIONS["bypass"]
        assert "risk" in content.lower()
        assert "Protected paths" in content

    def test_unknown_mode_returns_empty(self):
        assert MODE_ADDITIONS.get("nonexistent", "") == ""


# ---------------------------------------------------------------------------
# Dynamic section builders
# ---------------------------------------------------------------------------

class TestBuildEnvironmentSection:
    def test_minimal(self):
        result = build_environment_section("/tmp/ws")
        assert "## Environment" in result
        assert "/tmp/ws" in result

    def test_with_platform(self):
        result = build_environment_section("/tmp/ws", platform="darwin")
        assert "darwin" in result

    def test_with_tools(self):
        result = build_environment_section(
            "/tmp/ws", tools_available=["view", "str_replace", "run_command"]
        )
        assert "view" in result
        assert "str_replace" in result

    def test_no_platform_no_tools(self):
        result = build_environment_section("/tmp/ws")
        assert "Platform" not in result
        assert "Available tools" not in result


class TestBuildMemorySection:
    def test_none_returns_empty(self):
        assert build_memory_section(None) == ""

    def test_empty_returns_empty(self):
        assert build_memory_section("") == ""

    def test_content(self):
        result = build_memory_section("Always use type hints.")
        assert "User Context" in result
        assert "type hints" in result


class TestBuildAgentsMdSection:
    def test_none_returns_empty(self):
        assert build_agents_md_section(None) == ""

    def test_empty_list_returns_empty(self):
        assert build_agents_md_section([]) == ""

    def test_single_instruction(self):
        result = build_agents_md_section(["Run tests before committing."])
        assert "Project Instructions" in result
        assert "tests" in result

    def test_multiple_instructions(self):
        result = build_agents_md_section([
            "Rule A: use tabs",
            "Rule B: max line length 100",
        ])
        assert "Rule A" in result
        assert "Rule B" in result


# ---------------------------------------------------------------------------
# Full system prompt builder
# ---------------------------------------------------------------------------

class TestBuildSystemPrompt:
    def test_minimal_prompt(self):
        prompt = build_system_prompt(mode="auto", workspace="/tmp/ws")
        assert "BAGEL" in prompt
        assert "Environment" in prompt
        assert "Auto Mode" in prompt

    def test_contains_all_static_sections(self):
        prompt = build_system_prompt(workspace="/tmp/ws")
        assert "Task Execution" in prompt
        assert "Action Safety" in prompt
        assert "Tool Usage" in prompt
        assert "Output Style" in prompt
        assert "Fingerprint Graph" in prompt

    def test_mode_selection(self):
        plan = build_system_prompt(mode="plan", workspace="/tmp/ws")
        assert "Plan Mode" in plan
        build = build_system_prompt(mode="build", workspace="/tmp/ws")
        assert "Build Mode" in build

    def test_with_memory_and_agents(self):
        prompt = build_system_prompt(
            workspace="/tmp/ws",
            bagel_md_content="Use Python 3.12",
            agents_md_instructions=["Follow PEP 8"],
        )
        assert "User Context" in prompt
        assert "Python 3.12" in prompt
        assert "Project Instructions" in prompt
        assert "PEP 8" in prompt

    def test_without_memory_and_agents(self):
        prompt = build_system_prompt(workspace="/tmp/ws")
        assert "User Context" not in prompt
        assert "Project Instructions" not in prompt

    def test_unknown_mode_no_crash(self):
        prompt = build_system_prompt(mode="nonexistent", workspace="/tmp/ws")
        assert "BAGEL" in prompt  # static sections still present

    def test_default_mode_is_auto(self):
        prompt = build_system_prompt(workspace="/tmp/ws")
        assert "Auto Mode" in prompt


# ---------------------------------------------------------------------------
# File loaders
# ---------------------------------------------------------------------------

class TestLoadBagelMd:
    def test_file_exists(self, tmp_path):
        (tmp_path / "BAGEL.md").write_text("# My Rules\nUse type hints.", encoding="utf-8")
        content = load_bagel_md(tmp_path)
        assert content is not None
        assert "My Rules" in content

    def test_file_missing(self, tmp_path):
        assert load_bagel_md(tmp_path) is None

    def test_unreadable_file(self, tmp_path):
        bagel_md = tmp_path / "BAGEL.md"
        bagel_md.write_text("content", encoding="utf-8")
        bagel_md.chmod(0o000)
        try:
            result = load_bagel_md(tmp_path)
            assert result is None
        finally:
            bagel_md.chmod(0o644)


class TestLoadAgentsMd:
    def test_root_agents_md(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("Root instructions.", encoding="utf-8")
        instructions = load_agents_md(tmp_path)
        assert len(instructions) == 1
        assert "Root instructions" in instructions[0]

    def test_nested_agents_md(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("Root", encoding="utf-8")
        sub = tmp_path / "src" / "pkg"
        sub.mkdir(parents=True)
        (sub / "AGENTS.md").write_text("Package-level", encoding="utf-8")
        instructions = load_agents_md(tmp_path, cwd=sub)
        assert len(instructions) == 2
        # Closer (package) instruction comes first
        assert "Package-level" in instructions[0]

    def test_no_agents_md(self, tmp_path):
        assert load_agents_md(tmp_path) == []

    def test_cwd_equals_workspace(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("Only root", encoding="utf-8")
        instructions = load_agents_md(tmp_path, cwd=tmp_path)
        assert len(instructions) == 1

    def test_no_cwd_uses_root_only(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("Root", encoding="utf-8")
        sub = tmp_path / "src"
        sub.mkdir()
        (sub / "AGENTS.md").write_text("Sub", encoding="utf-8")
        # No cwd passed, only root loaded
        instructions = load_agents_md(tmp_path)
        assert len(instructions) == 1
        assert "Root" in instructions[0]

    def test_unreadable_agents_md_skipped(self, tmp_path):
        (tmp_path / "AGENTS.md").write_text("Root", encoding="utf-8")
        bad = tmp_path / "AGENTS2.md"
        bad.write_text("x", encoding="utf-8")
        bad.chmod(0o000)
        try:
            instructions = load_agents_md(tmp_path)
            assert len(instructions) == 1
        finally:
            bad.chmod(0o644)
            bad.unlink()
