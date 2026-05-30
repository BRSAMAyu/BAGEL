from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from bagel.cli.main import app
from bagel.evaluation.readiness import check_experiment_readiness


def test_readiness_reports_required_local_assets() -> None:
    report = check_experiment_readiness(Path("."), require_live_llm=False)

    assert any(check.name == "diagnostic:suite_count" and check.passed for check in report.checks)
    assert any(check.name == "manifest:configs/benchmarks/diagnostic.yaml" and check.passed for check in report.checks)
    assert any(check.name == "config:minimax_executor" and check.passed for check in report.checks)
    assert any(check.name == "config:glm_executor" and check.passed for check in report.checks)
    assert any(check.name == "config:deepseek_executor" and check.passed for check in report.checks)
    assert any(check.name == "config:live_multimodel_priority" and check.passed for check in report.checks)


def test_readiness_cli_outputs_json() -> None:
    result = CliRunner().invoke(app, ["experiment-readiness"])

    assert result.exit_code == 0
    assert '"checks"' in result.output
