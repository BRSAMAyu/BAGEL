from __future__ import annotations

from typer.testing import CliRunner
from bagel.cli import app


def test_cli_doctor():
    runner = CliRunner()
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0 or result.exit_code == 1
    assert "Environment Diagnostics" in result.stdout


def test_cli_history():
    runner = CliRunner()
    result = runner.invoke(app, ["history", "--limit", "5"])
    assert result.exit_code == 0
    # Should say no past session logs if empty, or show table
    assert "history" in result.stdout or "history" in result.stdout.lower() or "No past" in result.stdout


def test_cli_bench():
    runner = CliRunner()
    result = runner.invoke(app, ["bench"])
    assert result.exit_code == 0
    assert "Live Benchmark Progress Indicator" in result.stdout
