from __future__ import annotations

import json
from pathlib import Path

from bagel.evaluation.external_cli import ExternalCLIAgent, ExternalCLIRunner, load_external_cli_agents
from bagel.schemas.task import CodingTask


def test_external_cli_agent_config_loads() -> None:
    agents = load_external_cli_agents(Path("configs/external_cli_agents.yaml"))

    assert agents
    assert agents[0].name == "claude_code_blackbox"
    assert "{prompt}" in agents[0].command


def test_external_cli_runner_checkpointable_blackbox_smoke(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    task = CodingTask(
        task_id="external_smoke",
        name="external smoke",
        repo_path=repo,
        test_command="python -m pytest -q",
        description="Leave the passing test untouched.",
        target_files=["test_ok.py"],
    )
    agent = ExternalCLIAgent(
        name="noop_cli",
        command=[
            "python",
            "-c",
            "import json; print(json.dumps({'ok': True}))",
        ],
        timeout_seconds=30,
    )
    output = tmp_path / "external_report.json"

    report = ExternalCLIRunner(runs_dir=tmp_path / "runs", disk_limit_mb=100).run_suite(
        suite_id="external_smoke",
        tasks=[task],
        agents=[agent],
        output_path=output,
    )

    assert output.exists()
    assert len(report.results) == 1
    assert report.results[0].success is True
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["results"][0]["metrics"]["external_cli"] is True


def test_external_cli_runner_emits_swebench_predictions_without_oracles(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "bug.py").write_text("VALUE = 1\n", encoding="utf-8")
    task = CodingTask(
        task_id="synthetic__phase-c-001",
        name="phase c smoke",
        repo_path=repo,
        test_command="python -m pytest -q",
        description="Change VALUE to 2.",
        target_files=["SHOULD_NOT_LEAK.py"],
        metadata={
            "gold_patch": "diff --git a/bug.py b/bug.py\n",
            "fail_to_pass": ["test_oracle"],
            "test_patch": "oracle",
        },
    )
    agent = ExternalCLIAgent(
        name="fake_bagel_cli",
        command=[
            "python",
            "-c",
            (
                "import sys; from pathlib import Path; prompt = sys.argv[1]; "
                "assert 'SHOULD_NOT_LEAK' not in prompt; "
                "assert 'gold_patch' not in prompt; "
                "Path('bug.py').write_text('VALUE = 2\\n')"
            ),
            "{prompt}",
        ],
        timeout_seconds=30,
    )
    output = tmp_path / "predictions.jsonl"

    manifest = ExternalCLIRunner(runs_dir=tmp_path / "runs", disk_limit_mb=100).run_swebench_suite(
        suite_id="phase_c_smoke",
        tasks=[task],
        agent=agent,
        predictions_path=output,
        skip_harness=True,
    )

    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 1
    assert set(rows[0]) == {"instance_id", "model_name_or_path", "model_patch"}
    assert rows[0]["instance_id"] == "synthetic__phase-c-001"
    assert "VALUE = 2" in rows[0]["model_patch"]
    assert manifest["phase"] == "phase_c_bagel_cli_blackbox"
    assert manifest["prediction_count"] == 1
    assert "no target_files" in manifest["oracle_policy"]

    task_records = output.with_name("predictions_task_records.jsonl")
    sidecar = json.loads(task_records.read_text(encoding="utf-8").strip())
    assert sidecar["phase"] == "phase_c_bagel_cli_blackbox"
    prompt_text = Path(sidecar["prompt_path"]).read_text(encoding="utf-8")
    assert "SHOULD_NOT_LEAK" not in prompt_text
    assert "gold_patch" not in prompt_text
