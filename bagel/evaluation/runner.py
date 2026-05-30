from __future__ import annotations

import json
import os
import shutil
import signal
import tempfile
import traceback
from pathlib import Path
from typing import Any

from bagel.config.loader import BagelConfig
from bagel.evaluation.baselines import BaselineRunner
from bagel.evaluation.metrics import SameBudgetEnforcer, compute_metrics, summarize_results
from bagel.evaluation.reports import write_aggregate_report, write_metrics_markdown
from bagel.schemas.task import AgentConfig, CodingTask, ExperimentReport, TaskResult, ValidationReport, BridgeReport
from bagel.evaluation.statistics import bootstrap_ci, mcnemar_test, paired_win_loss_tie, cohens_d


class _TimeoutError(Exception):
    pass


def _run_with_timeout(fn, timeout_seconds: int):
    """Run *fn* with a wall-clock timeout. Returns result or raises _TimeoutError."""
    import threading

    result_container: list[Any] = []
    error_container: list[BaseException] = []

    def target():
        try:
            result_container.append(fn())
        except BaseException as exc:
            error_container.append(exc)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout=timeout_seconds)

    if thread.is_alive():
        raise _TimeoutError(f"Run exceeded {timeout_seconds}s timeout")

    if error_container:
        raise error_container[0]
    return result_container[0]


def _atomic_write_json(path: Path, data: Any) -> None:
    """Write JSON atomically: write to temp, then os.replace()."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ckpt_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class ExperimentRunner:
    """Orchestrates multi-task, multi-agent evaluation suites."""

    def __init__(self, config: BagelConfig | None = None) -> None:
        self.config = config or BagelConfig()
        self.baselines = BaselineRunner(self.config)

    def _clean_result_workspace(self, result: TaskResult) -> None:
        """Delete only the workspace that belongs to a completed result.

        Benchmark shards may run in separate processes while sharing the same
        ``runs/`` directory.  A global scan-and-delete can remove another
        still-running BAGEL workspace, turning valid runs into spurious
        ``No such file or directory`` or git lock failures.
        """
        report_path = Path(result.report_path) if result.report_path else None
        run_dir = report_path.parent if report_path and report_path.is_file() else report_path
        if not run_dir or not run_dir.exists() or not run_dir.name.startswith("run_"):
            return
        for sub in ["workspace", "shadow_worktrees"]:
            target = run_dir / sub
            if target.exists():
                try:
                    shutil.rmtree(target)
                except Exception:
                    pass

    def run_suite(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_path: Path | None = None,
        *,
        budget_enforcer: SameBudgetEnforcer | None = None,
    ) -> ExperimentReport:
        """Run all task x agent combinations and produce a report."""
        checkpoint_path = None
        completed_keys: set[tuple[str, str]] = set()
        results = []

        # Total runs for progress logging
        total = len(tasks) * len(agents)

        # Load checkpoint
        if output_path:
            checkpoint_path = output_path.parent / f"{output_path.stem}_checkpoint.json"
            if checkpoint_path.exists():
                try:
                    from pydantic import TypeAdapter
                    checkpoint_data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                    serialized = checkpoint_data.get("results", [])
                    adapter = TypeAdapter(list[TaskResult])
                    results = adapter.validate_python(serialized)
                    for r in results:
                        completed_keys.add((r.task_id, r.metrics.get("baseline_kind", "") or "bagel_full"))
                    print(f"Resumed from checkpoint: {len(results)} completed, {total - len(results)} remaining")
                except Exception:
                    results = []

        run_idx = len(results)
        for task in tasks:
            for agent in agents:
                key = (task.task_id, agent.kind)
                if key in completed_keys:
                    continue
                run_idx += 1
                try:
                    per_run_timeout = 600  # 10 minutes per task×agent run
                    res = _run_with_timeout(
                        lambda t=task, a=agent: self.baselines.run(t, a),
                        timeout_seconds=per_run_timeout,
                    )
                except _TimeoutError:
                    run_id_for_err = f"timeout_{task.task_id}_{agent.kind}"
                    res = TaskResult(
                        run_id=run_id_for_err,
                        task_id=task.task_id,
                        success=False,
                        final_patch="",
                        metrics={"baseline_kind": agent.kind, "timeout": True},
                    )
                    print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: TIMEOUT after {per_run_timeout}s")
                except Exception as exc:
                    run_id_for_err = f"error_{task.task_id}_{agent.kind}"
                    print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: ERROR: {exc}")
                    res = TaskResult(
                        run_id=run_id_for_err,
                        task_id=task.task_id,
                        success=False,
                        final_patch="",
                        metrics={"baseline_kind": agent.kind, "error": str(exc)[:200]},
                    )
                results.append(res)
                print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: success={res.success}")

                # Clean up only this completed run's workspace.  Never scan the
                # global runs directory while other shard processes may be live.
                self._clean_result_workspace(res)

                # Save checkpoint atomically
                if checkpoint_path:
                    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                    serialized = [r.model_dump(mode="json") for r in results]
                    _atomic_write_json(checkpoint_path, {"results": serialized})

        # Delete checkpoint on successful completion
        if checkpoint_path and checkpoint_path.exists():
            try:
                checkpoint_path.unlink()
            except Exception:
                pass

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

    def run_validation_suite(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_dir: Path,
        *,
        repeat_runs: int = 3,
        seed: int = 42,
        enforce_split: str = "validation",
        auto_optimize: bool = False,
    ) -> ValidationReport:
        """Frozen validation: repeat_runs x (task x agent) matrix.

        Statistical analysis: bootstrap CI, McNemar test, paired win/loss/tie.
        """
        results = []
        for run_idx in range(repeat_runs):
            for task in tasks:
                for agent in agents:
                    res = self.baselines.run(task, agent)
                    # Track run index within metrics
                    if not res.metrics:
                        res.metrics = {}
                    res.metrics["run_idx"] = run_idx
                    results.append(res)
                    self._clean_result_workspace(res)

        metrics_table = summarize_results(results)

        # Statistical analysis
        stats = {}
        agent_success_rates = {}
        for agent in agents:
            kind = agent.kind
            agent_res = [
                r for r in results
                if r.metrics.get("baseline_kind") == kind
                or (kind == "bagel_full" and not r.metrics.get("baseline_kind"))
            ]
            if agent_res:
                success_values = [1.0 if r.success else 0.0 for r in agent_res]
                low, high = bootstrap_ci(success_values, n_bootstrap=1000, seed=seed)
                mean_success = sum(success_values) / len(success_values)
                agent_success_rates[kind] = {
                    "mean": mean_success,
                    "ci_lower": low,
                    "ci_upper": high,
                }
        stats["agent_success_rates"] = agent_success_rates

        # Pairwise comparison against bagel_full
        bagel_by_key = {}
        for r in results:
            kind = r.metrics.get("baseline_kind") or "bagel_full"
            if kind == "bagel_full":
                key = (r.task_id, r.metrics.get("run_idx", 0))
                bagel_by_key[key] = r.success

        comparisons = {}
        for agent in agents:
            kind = agent.kind
            if kind == "bagel_full":
                continue

            pairs = []
            agent_res = [r for r in results if r.metrics.get("baseline_kind") == kind]
            for r in agent_res:
                key = (r.task_id, r.metrics.get("run_idx", 0))
                if key in bagel_by_key:
                    pairs.append((bagel_by_key[key], r.success))

            if pairs:
                chi2, p_val = mcnemar_test(pairs)
                wins = sum(1 for b_suc, a_suc in pairs if b_suc and not a_suc)
                losses = sum(1 for b_suc, a_suc in pairs if not b_suc and a_suc)
                ties = sum(1 for b_suc, a_suc in pairs if b_suc == a_suc)
                wlt = {"win": wins, "loss": losses, "tie": ties}
                comparisons[kind] = {
                    "mcnemar_chi2": chi2,
                    "mcnemar_p_value": p_val,
                    "paired_wlt": wlt,
                }
        stats["comparisons_with_bagel_full"] = comparisons

        report = ValidationReport(
            results=results,
            metrics_table=metrics_table,
            statistics=stats,
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / "validation_report.json"
        report_path.write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, default=str),
            encoding="utf-8",
        )

        return report

    def run_bridge_tasks(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_dir: Path,
    ) -> BridgeReport:
        """Bridge tasks: single run, detailed trace analysis."""
        results = []
        for task in tasks:
            for agent in agents:
                res = self.baselines.run(task, agent)
                results.append(res)
                self._clean_result_workspace(res)

        metrics_table = summarize_results(results)

        # Collect detailed traces
        traces = []
        for r in results:
            traces.append({
                "task_id": r.task_id,
                "agent_kind": r.metrics.get("baseline_kind") or "bagel_full",
                "success": r.success,
                "iterations": r.metrics.get("iterations", 0),
                "tool_calls": r.metrics.get("tool_call_count", 0),
                "cost_usd": r.metrics.get("model_cost_usd", 0.0),
                "report_path": r.report_path,
            })

        report = BridgeReport(
            results=results,
            metrics_table=metrics_table,
            traces=traces,
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / "bridge_report.json"
        report_path.write_text(
            json.dumps(report.model_dump(mode="json"), indent=2, default=str),
            encoding="utf-8",
        )

        return report
