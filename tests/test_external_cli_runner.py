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
