"""Tests for the new same-model scaffold baselines: direct_local_retry, codex_like, claude_like, and openhands_like."""
from __future__ import annotations

from pathlib import Path
import pytest

from bagel.config.loader import BagelConfig
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask


@pytest.fixture
def mock_repo_path(tmp_path):
    repo = tmp_path / "dummy_repo"
    repo.mkdir()
    (repo / "src").mkdir()
    (repo / "src" / "core.py").write_text("def run():\n    return 42\n")
    # Init git repo to allow diff
    import subprocess
    subprocess.run(["git", "init"], cwd=repo, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
    subprocess.run(["git", "add", "src/core.py"], cwd=repo, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
    return repo


def test_scaffold_baselines_dispatch(mock_repo_path):
    config = BagelConfig()
    # Configure deterministic fallbacks/stubs if model gateway isn't connected
    runner = BaselineRunner(config)

    patch_content = "diff --git a/src/core.py b/src/core.py\n--- a/src/core.py\n+++ b/src/core.py\n@@ -1,2 +1,2 @@\n def run():\n-    return 42\n+    return 42\n"

    task = CodingTask(
        name="test_scaffold_task",
        description="Fix the function",
        repo_path=str(mock_repo_path),
        target_files=["src/core.py"],
        test_command="git status",
        metadata={
            "repair_patch": patch_content,
            "baseline_naive_patch": patch_content,
        },
    )

    # 1. direct_local_retry
    agent_dlr = AgentConfig(name="dlr", kind="direct_local_retry", options={"max_iterations": 1})
    res_dlr = runner.run(task, agent_dlr)
    assert res_dlr.task_id == task.task_id
    assert res_dlr.metrics["baseline_kind"] == "direct_local_retry"

    # 2. codex_like
    agent_codex = AgentConfig(name="codex", kind="codex_like", options={"max_iterations": 1})
    res_codex = runner.run(task, agent_codex)
    assert res_codex.task_id == task.task_id
    assert res_codex.metrics["baseline_kind"] == "codex_like"

    # 3. claude_like
    agent_claude = AgentConfig(name="claude", kind="claude_like", options={"max_iterations": 1})
    res_claude = runner.run(task, agent_claude)
    assert res_claude.task_id == task.task_id
    assert res_claude.metrics["baseline_kind"] == "claude_like"

    # 4. openhands_like
    agent_oh = AgentConfig(name="oh", kind="openhands_like", options={"max_iterations": 1})
    res_oh = runner.run(task, agent_oh)
    assert res_oh.task_id == task.task_id
    assert res_oh.metrics["baseline_kind"] == "openhands_like"
