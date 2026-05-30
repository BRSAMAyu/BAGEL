from __future__ import annotations

import json
from pathlib import Path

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
