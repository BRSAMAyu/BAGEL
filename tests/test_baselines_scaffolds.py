"""Tests for the new same-model scaffold baselines: direct_local_retry, codex_like, claude_like, and openhands_like."""
from __future__ import annotations

from pathlib import Path
import pytest

from bagel.config.loader import BagelConfig
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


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


def test_bagel_full_hides_oracle_metadata_by_default(mock_repo_path, monkeypatch):
    runner = BaselineRunner(BagelConfig())
    seen_metadata = {}
    seen_config = {}

    class DummyRuntime:
        def __init__(self, config):
            seen_config["max_iterations"] = config.runtime.max_iterations

        def run_task(self, task):
            seen_metadata.update(task.metadata)
            from bagel.schemas.task import TaskResult

            return TaskResult(
                run_id="run_dummy",
                task_id=task.task_id,
                success=True,
                final_patch="",
                metrics={},
            )

    monkeypatch.setattr("bagel.runtime.BagelRuntime", DummyRuntime)
    task = CodingTask(
        name="oracle_task",
        description="Fix task",
        repo_path=str(mock_repo_path),
        target_files=["src/core.py"],
        test_command="git status",
        metadata={
            "repair_patch": "oracle",
            "baseline_naive_patch": "naive",
            "expected_faulty_belief": "answer",
            "expected_probe_type": "answer_probe",
            "gold_patch": "diff --git a/src/core.py b/src/core.py\n",
            "mechanism_family": "shape_broadcasting",
        },
    )

    result = runner.run(task, AgentConfig(name="bagel", kind="bagel_full", budget_iterations=2))

    assert result.metrics["oracle_metadata_hidden"] is True
    assert seen_config["max_iterations"] == 2
    assert "repair_patch" not in seen_metadata
    assert "baseline_naive_patch" not in seen_metadata
    assert "expected_faulty_belief" not in seen_metadata
    assert "expected_probe_type" not in seen_metadata
    assert "gold_patch" not in seen_metadata
    assert seen_metadata["mechanism_family"] == "shape_broadcasting"


def test_bagel_full_can_expose_oracle_metadata_for_controlled_validation(mock_repo_path, monkeypatch):
    runner = BaselineRunner(BagelConfig())
    seen_metadata = {}
    seen_config = {}

    class DummyRuntime:
        def __init__(self, config):
            seen_config["profile"] = config.runtime.profile
            seen_config["max_repair_tool_calls"] = config.runtime.max_repair_tool_calls

        def run_task(self, task):
            seen_metadata.update(task.metadata)
            from bagel.schemas.task import TaskResult

            return TaskResult(
                run_id="run_dummy",
                task_id=task.task_id,
                success=True,
                final_patch="",
                metrics={},
            )

    monkeypatch.setattr("bagel.runtime.BagelRuntime", DummyRuntime)
    task = CodingTask(
        name="oracle_task",
        description="Fix task",
        repo_path=str(mock_repo_path),
        target_files=["src/core.py"],
        test_command="git status",
        metadata={"repair_patch": "oracle"},
    )

    runner.run(
        task,
        AgentConfig(
            name="bagel",
            kind="bagel_full",
            options={
                "expose_oracle_metadata": True,
                "profile": "performance_mode",
                "max_repair_tool_calls": 2,
            },
        ),
    )

    assert seen_metadata["repair_patch"] == "oracle"
    assert seen_config["profile"] == "performance_mode"
    assert seen_config["max_repair_tool_calls"] == 2


def test_no_precommit_ablation_uses_direct_retry_control(mock_repo_path, monkeypatch):
    runner = BaselineRunner(BagelConfig())
    seen = {}

    def fake_direct_retry(self, task, agent):
        seen["kind"] = agent.kind
        return TaskResult(
            run_id="run_direct",
            task_id=task.task_id,
            success=False,
            final_patch="",
            metrics={"baseline_kind": agent.kind},
        )

    monkeypatch.setattr(BaselineRunner, "_run_direct_local_retry", fake_direct_retry)
    task = CodingTask(
        name="no_precommit_task",
        description="Fix task",
        repo_path=str(mock_repo_path),
        target_files=["src/core.py"],
        test_command="git status",
    )

    result = runner.run(task, AgentConfig(name="ablate", kind="bagel_no_precommit", budget_iterations=3))

    assert seen["kind"] == "direct_local_retry"
    assert result.metrics["baseline_kind"] == "bagel_no_precommit"
    assert result.metrics["ablation_control_path"] == "direct_local_retry_without_belief_precommit"


def test_no_fig_ablation_is_stronger_than_no_probe():
    runner = BaselineRunner(BagelConfig())

    no_fig = runner._variant_config(AgentConfig(name="no_fig", kind="bagel_no_fig"))
    no_probe = runner._variant_config(AgentConfig(name="no_probe", kind="bagel_no_probe"))

    assert no_fig.probe.max_probes_per_failure == 0
    assert no_fig.probe.max_tiebreaker_probes == 0
    assert no_fig.static_analysis.shadow_graph_projection is False
    assert no_fig.static_analysis.extract_necessity_max_new_beliefs == 0
    assert no_fig.arbiter.entropy_threshold == 999.0
    assert no_probe.probe.max_probes_per_failure == 0
    assert no_probe.static_analysis.shadow_graph_projection is True


def test_swebench_target_files_do_not_use_gold_patch_by_default(mock_repo_path):
    runner = BaselineRunner(BagelConfig())
    task = CodingTask(
        name="swebench_public",
        description="Fix a public SWE-bench task",
        repo_path=str(mock_repo_path),
        target_files=[],
        test_command="pytest",
        metadata={
            "fail_to_pass": ["tests/test_public.py::test_bug"],
            "gold_patch": "diff --git a/src/core.py b/src/core.py\n--- a/src/core.py\n+++ b/src/core.py\n",
        },
    )

    assert runner._derive_swebench_target_files(task) == []


def test_swebench_gold_patch_target_files_require_explicit_oracle_opt_in(mock_repo_path):
    runner = BaselineRunner(BagelConfig())
    task = CodingTask(
        name="swebench_controlled",
        description="Controlled oracle localization diagnostic",
        repo_path=str(mock_repo_path),
        target_files=[],
        test_command="pytest",
        metadata={
            "allow_gold_patch_target_files": True,
            "fail_to_pass": ["tests/test_public.py::test_bug"],
            "gold_patch": (
                "diff --git a/tests/test_core.py b/tests/test_core.py\n"
                "--- a/tests/test_core.py\n+++ b/tests/test_core.py\n"
                "diff --git a/src/core.py b/src/core.py\n"
                "--- a/src/core.py\n+++ b/src/core.py\n"
            ),
        },
    )

    assert runner._derive_swebench_target_files(task) == ["src/core.py"]
