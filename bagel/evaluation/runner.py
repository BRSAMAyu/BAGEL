from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.config.loader import BagelConfig
from bagel.evaluation.baselines import BaselineRunner
from bagel.evaluation.metrics import SameBudgetEnforcer, compute_metrics, summarize_results
from bagel.evaluation.reports import write_aggregate_report, write_metrics_markdown
from bagel.schemas.task import AgentConfig, CodingTask, ExperimentReport


class ExperimentRunner:
    """Orchestrates multi-task, multi-agent evaluation suites."""

    def __init__(self, config: BagelConfig | None = None) -> None:
        self.config = config or BagelConfig()
        self.baselines = BaselineRunner(self.config)

    def run_suite(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_path: Path | None = None,
        *,
        budget_enforcer: SameBudgetEnforcer | None = None,
    ) -> ExperimentReport:
        """Run all task x agent combinations and produce a report.

        Parameters
        ----------
        tasks:
            Coding tasks to evaluate.
        agents:
            Agent configurations to test.
        output_path:
            If provided, write the report JSON to this path.
        budget_enforcer:
            Optional budget enforcer to validate same-budget compliance.
            When provided, compliance data is attached to the report.
        """
        results = []
        for task in tasks:
            for agent in agents:
                results.append(self.baselines.run(task, agent))

        metrics_table = summarize_results(results)
        report = ExperimentReport(results=results, metrics_table=metrics_table)

        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            report_data = report.model_dump(mode="json")

            # Attach aggregate metrics
            aggregate = compute_metrics(results)
            report_data["aggregate_metrics"] = aggregate

            # Attach budget compliance if enforcer is provided
            if budget_enforcer is not None:
                compliance = budget_enforcer.compliance_report(results)
                report_data["budget_compliance"] = compliance

            output_path.write_text(
                json.dumps(report_data, indent=2, default=str),
                encoding="utf-8",
            )

            # Also write markdown outputs
            write_metrics_markdown(report, output_path.parent / "metrics_table.md")
            write_aggregate_report(aggregate, output_path.parent / "aggregate_metrics.md")

        return report

    def run_comparison(
        self,
        tasks: list[CodingTask],
        baseline_agents: list[AgentConfig],
        bagel_agent: AgentConfig,
        output_dir: Path | None = None,
        *,
        token_budget: int = 200000,
        time_budget_seconds: int = 3600,
        tool_budget: int = 50,
    ) -> dict[str, Any]:
        """Run a direct comparison between BAGEL and baseline agents.

        All agents are run under the same budget constraints and the results
        are compared head-to-head.

        Parameters
        ----------
        tasks:
            Coding tasks to evaluate.
        baseline_agents:
            Baseline agent configurations.
        bagel_agent:
            The BAGEL agent configuration.
        output_dir:
            If provided, write reports to this directory.
        token_budget, time_budget_seconds, tool_budget:
            Budget constraints for fair comparison.

        Returns
        -------
        dict with per-agent aggregate metrics and budget compliance.
        """
        enforcer = SameBudgetEnforcer(
            token_budget=token_budget,
            time_budget_seconds=time_budget_seconds,
            tool_budget=tool_budget,
        )

        all_agents = baseline_agents + [bagel_agent]
        report = self.run_suite(
            tasks, all_agents, output_dir / "full_report.json" if output_dir else None,
            budget_enforcer=enforcer,
        )

        # Split results by agent kind
        comparison: dict[str, Any] = {
            "agents": {},
            "budget_compliance": enforcer.compliance_report(report.results),
        }

        for agent in all_agents:
            kind = agent.kind
            agent_results = [
                r for r in report.results
                if r.metrics.get("baseline_kind") == kind
                or (kind == "bagel_full" and not r.metrics.get("baseline_kind"))
            ]
            if agent_results:
                comparison["agents"][kind] = compute_metrics(agent_results)

        if output_dir:
            comparison_path = output_dir / "comparison.json"
            comparison_path.write_text(
                json.dumps(comparison, indent=2, default=str),
                encoding="utf-8",
            )

        return comparison
