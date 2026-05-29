from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from bagel.evaluation.runner import ExperimentRunner
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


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
