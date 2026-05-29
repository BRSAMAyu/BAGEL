from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from bagel.optimizer.metrics_analyzer import MetricsAnalyzer
from bagel.schemas.task import TaskResult


@dataclass(frozen=True)
class GuardResult:
    accepted: bool
    checks: dict[str, bool]
    regressions: list[str]
    command_outputs: dict[str, str]


class RegressionGuard:
    """Runs tests and metric guards before accepting automatic improvements."""

    def run(
        self,
        *,
        before: list[TaskResult],
        after: list[TaskResult],
        commands: list[str] | None = None,
        cwd: Path = Path("."),
    ) -> GuardResult:
        commands = commands or ["python -m pytest tests/ --tb=short -q"]
        outputs: dict[str, str] = {}
        checks: dict[str, bool] = {}
        for command in commands:
            proc = subprocess.run(command, shell=True, cwd=cwd, text=True, capture_output=True, timeout=600)
            outputs[command] = (proc.stdout + proc.stderr)[-4000:]
            checks[f"command:{command}"] = proc.returncode == 0
        regressions = MetricsAnalyzer().detect_regressions(before, after) if before and after else []
        checks["no_metric_regression"] = not regressions
        accepted = all(checks.values())
        return GuardResult(accepted=accepted, checks=checks, regressions=regressions, command_outputs=outputs)
