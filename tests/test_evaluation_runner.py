from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from bagel.evaluation.runner import ExperimentRunner, default_timeout_for_agent
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


def test_default_timeout_for_agent_caps_known_slow_baselines():
    assert default_timeout_for_agent(AgentConfig(name="r", kind="reflexion")) == 120
    assert default_timeout_for_agent(AgentConfig(name="m", kind="fixed_multi_agent")) == 120
    assert default_timeout_for_agent(AgentConfig(name="c", kind="claude_like")) == 120
    assert default_timeout_for_agent(AgentConfig(name="s", kind="single_pass")) == 300


def test_default_timeout_for_agent_preserves_explicit_override():
    agent = AgentConfig(name="slow", kind="reflexion", options={"timeout_seconds": 77})

    assert default_timeout_for_agent(agent) == 77


def test_run_validation_suite(tmp_path):
    runner = ExperimentRunner()
    
    # Mock self.baselines.run
    mock_run = MagicMock()
    runner.baselines.run = mock_run

    # Create dummy outputs
    task1 = CodingTask(name="task1", repo_path=tmp_path, test_command="pytest", description="desc1")
    agent_bagel = AgentConfig(name="bagel", kind="bagel_full")
    agent_react = AgentConfig(name="react", kind="react")

    # Set mock returns
    res_bagel = TaskResult(
        run_id="run_b",
        task_id=task1.task_id,
        success=True,
        final_patch="diff",
        metrics={"baseline_kind": None, "iterations": 2, "model_cost_usd": 0.01},
    )
    res_react = TaskResult(
        run_id="run_r",
        task_id=task1.task_id,
        success=False,
        final_patch="diff2",
        metrics={"baseline_kind": "react", "iterations": 3, "model_cost_usd": 0.02},
    )

    mock_run.side_effect = [res_bagel, res_react, res_bagel, res_react]

    report = runner.run_validation_suite(
        tasks=[task1],
        agents=[agent_bagel, agent_react],
        output_dir=tmp_path,
        repeat_runs=2,
    )

    assert len(report.results) == 4
    assert (tmp_path / "validation_report.json").exists()
    
    # Read output and check values
    data = json.loads((tmp_path / "validation_report.json").read_text(encoding="utf-8"))
    assert "agent_success_rates" in data["statistics"]
    assert "comparisons_with_bagel_full" in data["statistics"]
    assert data["statistics"]["agent_success_rates"]["bagel_full"]["mean"] == 1.0
    assert data["statistics"]["agent_success_rates"]["react"]["mean"] == 0.0


def test_run_bridge_tasks(tmp_path):
    runner = ExperimentRunner()
    mock_run = MagicMock()
    runner.baselines.run = mock_run

    task1 = CodingTask(name="task1", repo_path=tmp_path, test_command="pytest", description="desc1")
    agent_bagel = AgentConfig(name="bagel", kind="bagel_full")

    res = TaskResult(
        run_id="run_b",
        task_id=task1.task_id,
        success=True,
        final_patch="diff",
        metrics={"baseline_kind": "bagel_full", "iterations": 2, "tool_call_count": 5, "model_cost_usd": 0.01},
    )
    mock_run.return_value = res

    report = runner.run_bridge_tasks(
        tasks=[task1],
        agents=[agent_bagel],
        output_dir=tmp_path,
    )

    assert len(report.results) == 1
    assert len(report.traces) == 1
    assert report.traces[0]["task_id"] == task1.task_id
    assert report.traces[0]["success"] is True
    assert (tmp_path / "bridge_report.json").exists()


def test_workspace_cleanup_is_scoped_to_completed_result(tmp_path):
    runner = ExperimentRunner()

    completed = tmp_path / "run_completed"
    active = tmp_path / "run_active"
    for run_dir in (completed, active):
        (run_dir / "workspace").mkdir(parents=True)
        (run_dir / "shadow_worktrees").mkdir(parents=True)
        (run_dir / "report.md").write_text("report", encoding="utf-8")

    result = TaskResult(
        run_id="run_completed",
        task_id="task",
        success=True,
        final_patch="",
        metrics={"baseline_kind": "bagel_full"},
        report_path=str(completed / "report.md"),
    )

    runner._clean_result_workspace(result)

    assert not (completed / "workspace").exists()
    assert not (completed / "shadow_worktrees").exists()
    assert (active / "workspace").exists()
    assert (active / "shadow_worktrees").exists()


def test_run_suite_writes_iclr_sidecars(tmp_path, monkeypatch):
    monkeypatch.setenv("BAGEL_EXPERIMENT_INLINE_RUNNER", "1")
    runner = ExperimentRunner()

    task = CodingTask(name="task1", repo_path=tmp_path, test_command="pytest", description="desc1")
    agent = AgentConfig(name="single", kind="single_pass")
    result = TaskResult(
        run_id="run_1",
        task_id=task.task_id,
        success=False,
        final_patch="",
        metrics={
            "baseline_kind": "single_pass",
            "timeout": True,
            "token_in": 10,
            "token_out": 5,
            "token_cost": 15,
            "model_cost_usd": 0.01,
        },
    )
    runner.baselines.run = MagicMock(return_value=result)

    output = tmp_path / "experiment_report.json"
    report = runner.run_suite([task], [agent], output)

    assert len(report.results) == 1
    assert (tmp_path / "manifest.json").exists()
    assert (tmp_path / "task_records.jsonl").exists()
    assert (tmp_path / "failures.jsonl").exists()
    assert (tmp_path / "costs.jsonl").exists()

    task_record = json.loads((tmp_path / "task_records.jsonl").read_text(encoding="utf-8").strip())
    failure_record = json.loads((tmp_path / "failures.jsonl").read_text(encoding="utf-8").strip())
    cost_record = json.loads((tmp_path / "costs.jsonl").read_text(encoding="utf-8").strip())

    assert task_record["agent"] == "single_pass"
    assert task_record["timeout"] is True
    assert failure_record["run_id"] == "run_1"
    assert cost_record["token_cost"] == 15
