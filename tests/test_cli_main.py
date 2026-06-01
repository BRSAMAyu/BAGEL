from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from typer.testing import CliRunner
from bagel.cli import app


def test_cli_default_noninteractive_shows_help():
    runner = CliRunner()
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "BAGEL-Coder runtime" in result.stdout


def test_cli_doctor():
    runner = CliRunner()
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0 or result.exit_code == 1
    assert "System Health Diagnostics" in result.stdout


def test_cli_history():
    runner = CliRunner()
    result = runner.invoke(app, ["history", "--limit", "5"])
    assert result.exit_code == 0
    assert "history" in result.stdout or "history" in result.stdout.lower() or "No past" in result.stdout


def test_cli_bench(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    tasks = {
        "tasks": [
            {
                "name": "cli bench task",
                "repo_path": str(repo),
                "test_command": "python -m pytest -q",
                "description": "verify cli bench",
                "target_files": ["test_ok.py"],
            }
        ]
    }
    task_file = tmp_path / "tasks.json"
    task_file.write_text(json.dumps(tasks), encoding="utf-8")
    manifest = tmp_path / "suite.yaml"
    output = tmp_path / "report.json"
    manifest.write_text(
        f"""
suite_id: cli_bench_test
description: CLI bench smoke
sources:
  - name: local
    format: bagel_json
    path: {task_file}
agents:
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
output: {output}
""",
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(app, ["bench", "--config", str(manifest), "--output", str(output)])
    assert result.exit_code == 0
    assert "Benchmark Suite Completed" in result.stdout
    assert output.exists()


def test_cli_bench_missing_manifest_fails():
    runner = CliRunner()
    result = runner.invoke(app, ["bench", "--config", "/tmp/does-not-exist-bagel-suite.yaml"])
    assert result.exit_code != 0
    assert "benchmark config not found" in result.output


def test_cli_db_vacuum(tmp_path):
    import sqlite3
    db_file = tmp_path / "events.sqlite"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE test (id INTEGER PRIMARY KEY);")
    conn.execute("INSERT INTO test VALUES (1);")
    conn.commit()
    conn.close()

    runner = CliRunner()
    result = runner.invoke(app, ["db", "vacuum", str(db_file)])
    assert result.exit_code == 0
    assert "Vacuumed database" in result.stdout


def test_cli_workflow_show_formats(tmp_path):
    runner = CliRunner()

    init_res = runner.invoke(app, ["workflow", "init", str(tmp_path)])
    assert init_res.exit_code == 0

    exp_res = runner.invoke(app, ["workflow", "show", str(tmp_path), "--format", "experience"])
    assert exp_res.exit_code == 0
    assert "BAGEL Unified Experience Contract" in exp_res.stdout

    yaml_res = runner.invoke(app, ["workflow", "show", str(tmp_path), "--format", "yaml"])
    assert yaml_res.exit_code == 0
    assert "experience:" in yaml_res.stdout
    assert "surfaces:" in yaml_res.stdout

    bad_res = runner.invoke(app, ["workflow", "show", str(tmp_path), "--format", "invalid"])
    assert bad_res.exit_code != 0
    assert "format must be one of" in bad_res.output


def test_cli_create_status_report_roundtrip(tmp_path):
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "create",
            "--mission",
            "genesis",
            "--name",
            "demo",
            "--output",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0
    assert (tmp_path / ".bagel" / "progress.md").exists()
    assert (tmp_path / ".bagel" / "completion_horizon.yaml").exists()

    status_res = runner.invoke(app, ["status", "--workspace", str(tmp_path)])
    assert status_res.exit_code == 0
    assert "mission_type: genesis" in status_res.stdout

    report_res = runner.invoke(app, ["report", "--workspace", str(tmp_path)])
    assert report_res.exit_code == 0
    assert "BAGEL Mission Report" in report_res.stdout


def test_cli_resume_writes_summary(tmp_path, monkeypatch):
    from bagel.genesis.mission import DeliveryPackage, MissionType
    from bagel.genesis.runtime import GenesisRuntime

    (tmp_path / ".bagel").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".bagel" / "progress.md").write_text(
        "# BAGEL Genesis Progress\n\n## Vision\nhello\n\n## Mission Type: genesis\n## Product: demo\n",
        encoding="utf-8",
    )

    pkg = DeliveryPackage(
        mission_type=MissionType.GENESIS,
        workspace_path=str(tmp_path),
        product_name="demo",
        success=True,
        completed_phases=["vision_intake"],
    )
    monkeypatch.setattr(GenesisRuntime, "resume_mission", lambda self, workspace, run_id, from_phase_id=None: pkg)

    runner = CliRunner()
    result = runner.invoke(app, ["resume", "--workspace", str(tmp_path), "--run-id", "genesis_test"])
    assert result.exit_code == 0
    summary = tmp_path / ".bagel" / "mission_last_run.json"
    assert summary.exists()
    payload = json.loads(summary.read_text(encoding="utf-8"))
    assert payload["run_id"] == "genesis_test"


def test_cli_exec_one_shot(monkeypatch, tmp_path):
    from bagel.schemas.task import TaskResult
    import bagel.cli.runtime_factory as runtime_factory

    monkeypatch.chdir(tmp_path)
    (tmp_path / "auth.py").write_text("def login():\n    return True\n", encoding="utf-8")

    class _FakeRuntime:
        def __init__(self):
            self.workspace_manager = SimpleNamespace(
                detect_metadata=lambda _p: SimpleNamespace(test_commands=["python -m pytest -q"])
            )
            self.event_callback = None

        def run_task(self, _task):
            if self.event_callback:
                self.event_callback("IterationStarted", {"iteration": 1}, "runtime")
                self.event_callback("FeedbackReceived", {"result": "passed"}, "sandbox")
            return TaskResult(
                run_id="run_exec",
                task_id="task_exec",
                success=True,
                final_patch="",
                metrics={"model_cost_usd": 0.0},
            )

    monkeypatch.setattr(runtime_factory, "build_cli_runtime", lambda **_kwargs: (SimpleNamespace(), _FakeRuntime()))

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "exec",
            "--prompt",
            "fix auth",
            "--jsonl",
            "--eval-trace",
            str(tmp_path / "trace.json"),
        ],
    )
    assert result.exit_code == 0
    assert "run_exec" in result.stdout
    assert (tmp_path / "trace.json").exists()
