"""Tests for Wave 5F (Workflow + Git) and Wave 5H (Performance)."""
from __future__ import annotations

import subprocess
from pathlib import Path

from bagel.workflow.presets import (
    BUGFIX_WORKFLOW,
    FEATURE_WORKFLOW,
    MIGRATION_WORKFLOW,
    REFACTOR_WORKFLOW,
    REVIEW_WORKFLOW,
    TDD_WORKFLOW,
    WORKFLOWS,
    Workflow,
)
from bagel.git_integration.manager import GitManager
from bagel.performance.confidence_monitor import ConfidenceMonitor
from bagel.performance.cost_guard import CostAction, CostGuard
from bagel.performance.prompt_organizer import PromptOrganizer
from bagel.performance.token_compressor import compress_file


# --- Workflow Presets ---

def test_all_workflows_registered():
    assert set(WORKFLOWS.keys()) == {"tdd", "bugfix", "feature", "refactor", "migration", "review"}


def test_tdd_workflow_steps():
    assert TDD_WORKFLOW.name == "tdd"
    names = TDD_WORKFLOW.step_names()
    assert "write_test" in names
    assert "implement" in names
    assert "commit" in names


def test_bugfix_workflow_has_locate():
    names = BUGFIX_WORKFLOW.step_names()
    assert "locate" in names
    assert "fix" in names


def test_feature_workflow_steps():
    names = FEATURE_WORKFLOW.step_names()
    assert "plan" in names
    assert "implement" in names
    assert "review" in names


def test_review_workflow_readonly():
    # Review workflow should not have commit or implement steps
    assert REVIEW_WORKFLOW.name == "review"
    for step in REVIEW_WORKFLOW.steps:
        assert step.step_type.value in ("analyze", "review")


def test_migration_workflow_reversible():
    migrate_step = [s for s in MIGRATION_WORKFLOW.steps if s.name == "migrate"][0]
    assert migrate_step.contract.get("reversible") is True


def test_refactor_preserves_behavior():
    refactor_step = [s for s in REFACTOR_WORKFLOW.steps if s.name == "refactor"][0]
    assert refactor_step.contract.get("preserves_behavior") is True


# --- GitManager ---

def test_git_manager_commit(tmp_path):
    # Create a minimal git repo
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)

    (tmp_path / "test.txt").write_text("hello", encoding="utf-8")
    gm = GitManager(tmp_path)
    unit = gm.create_commit("Initial commit")
    assert unit.message == "Initial commit"


def test_git_manager_log(tmp_path):
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
    (tmp_path / "f.txt").write_text("a", encoding="utf-8")
    gm = GitManager(tmp_path)
    gm.create_commit("first")
    (tmp_path / "f.txt").write_text("b", encoding="utf-8")
    gm.create_commit("second")
    log = gm.get_log(n=2)
    assert len(log) == 2
    assert log[0]["message"] == "second"
    assert log[1]["message"] == "first"


# --- PromptOrganizer ---

def test_prompt_organizer_all_layers():
    org = PromptOrganizer()
    msgs = org.organize(
        system_prompt="You are BAGEL.",
        project_context="Project: test",
        task_context="Fix bug in auth.py",
        user_request="Fix the auth middleware",
    )
    assert len(msgs) == 4
    assert msgs[0].role == "system"
    assert msgs[0].content == "You are BAGEL."
    assert msgs[-1].role == "user"


def test_prompt_organizer_system_only():
    org = PromptOrganizer()
    msgs = org.organize(system_prompt="Be helpful.")
    assert len(msgs) == 1
    assert msgs[0].role == "system"


def test_prompt_organizer_ordering():
    org = PromptOrganizer()
    msgs = org.organize(
        system_prompt="SYS",
        project_context="PROJ",
        user_request="USER",
    )
    # System messages first, user last
    assert msgs[0].content == "SYS"
    assert msgs[1].content.startswith("<project_context>")
    assert msgs[-1].role == "user"
    assert msgs[-1].content == "USER"


# --- ConfidenceMonitor ---

def test_confidence_monitor_continue():
    cm = ConfidenceMonitor(threshold=0.3, window=3)
    cm.record(0.8)
    cm.record(0.9)
    cm.record(0.7)
    assert not cm.should_pause()
    assert cm.average_confidence() > 0.7


def test_confidence_monitor_pause():
    cm = ConfidenceMonitor(threshold=0.3, window=3)
    cm.record(0.1)
    cm.record(0.2)
    cm.record(0.1)
    assert cm.should_pause()


def test_confidence_monitor_not_enough_data():
    cm = ConfidenceMonitor(threshold=0.3, window=3)
    cm.record(0.1)
    assert not cm.should_pause()


def test_confidence_monitor_reset():
    cm = ConfidenceMonitor()
    cm.record(0.1)
    cm.record(0.1)
    cm.record(0.1)
    cm.reset()
    assert not cm.should_pause()


def test_confidence_monitor_mixed():
    cm = ConfidenceMonitor(threshold=0.3, window=3)
    cm.record(0.9)
    cm.record(0.8)
    cm.record(0.1)
    assert not cm.should_pause()  # Average still above threshold


# --- TokenCompressor ---

def test_compress_target_file():
    code = "def foo():\n    return 42\n"
    result = compress_file(code, is_target=True)
    assert result == code  # Target files get full content


def test_compress_non_target():
    code = "import os\n\ndef foo():\n    return 42\n\ndef bar(x: int) -> str:\n    return str(x)\n"
    result = compress_file(code, is_target=False)
    assert "def foo" in result
    assert "def bar" in result
    assert "return 42" not in result  # Body stripped


def test_compress_class():
    code = "class MyClass:\n    def method(self, x: int) -> str:\n        return str(x)\n"
    result = compress_file(code, is_target=False)
    assert "class MyClass" in result
    assert "def method" in result


def test_compress_invalid_syntax():
    code = "this is not valid python {{{"
    result = compress_file(code, is_target=False)
    assert len(result) > 0  # Falls back to truncation


def test_compress_empty():
    result = compress_file("", is_target=False)
    assert result == ""
