from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ImprovementPlan:
    title: str
    suspected_module: str
    allowed_automatic: bool
    rationale: str
    proposed_changes: list[str] = field(default_factory=list)
    validation_commands: list[str] = field(default_factory=list)
    rollback_condition: str = "Reject if tests fail, event replay fails, or primary metric regresses."


class ImprovementPlanner:
    """Rule-based planner for Dev/Validation auto-optimization."""

    def plan(
        self,
        aggregate_metrics: dict[str, Any],
        failure_rows: list[dict[str, Any]],
    ) -> list[ImprovementPlan]:
        plans: list[ImprovementPlan] = []
        valid_probe = aggregate_metrics.get("valid_probe_rate_mean", 0.0)
        noisy_probe = aggregate_metrics.get("noisy_probe_rate_mean", 0.0)
        recovery = aggregate_metrics.get("recovery_after_first_failure", 0.0)
        cost = aggregate_metrics.get("cost_to_success", 0.0)

        if valid_probe < 0.70:
            plans.append(
                ImprovementPlan(
                    title="Improve deterministic probe validity",
                    suspected_module="ProbeEngine",
                    allowed_automatic=True,
                    rationale=f"valid_probe_rate_mean={valid_probe:.3f} below 0.70 target.",
                    proposed_changes=[
                        "Inspect ProbeSanityChecker rejection reasons.",
                        "Add pre-flight type profiling hints for common target objects.",
                        "Reduce max_probes_per_failure if probes are mostly invalid.",
                    ],
                    validation_commands=["python -m pytest tests/test_sandbox.py tests/test_arbiter.py -q"],
                )
            )
        if noisy_probe > 0.20:
            plans.append(
                ImprovementPlan(
                    title="Dampen flaky probe feedback",
                    suspected_module="Sandbox",
                    allowed_automatic=True,
                    rationale=f"noisy_probe_rate_mean={noisy_probe:.3f} above 0.20 target.",
                    proposed_changes=[
                        "Increase volatility re-execution for high-impact probes.",
                        "Quarantine tasks with repeated noisy_signal labels.",
                    ],
                    validation_commands=["python -m pytest tests/test_budget_and_sandbox.py tests/test_sandbox.py -q"],
                )
            )
        if recovery < 0.70:
            plans.append(
                ImprovementPlan(
                    title="Increase attribution help after first failure",
                    suspected_module="Arbiter",
                    allowed_automatic=True,
                    rationale=f"recovery_after_first_failure={recovery:.3f} below 0.70 target.",
                    proposed_changes=[
                        "Lower entropy_threshold on Dev/Validation only.",
                        "Increase max_probes_per_failure by one if cost budget permits.",
                    ],
                    validation_commands=["python -m pytest tests/test_arbiter.py tests/test_runtime_integration.py -q"],
                    rollback_condition="Reject if cost_to_success rises without recovery gain.",
                )
            )
        if cost > 8:
            plans.append(
                ImprovementPlan(
                    title="Reduce attribution overhead",
                    suspected_module="RuntimeOrchestrator",
                    allowed_automatic=True,
                    rationale=f"cost_to_success={cost:.3f} exceeds early-stage target of 8 tool calls.",
                    proposed_changes=[
                        "Raise entropy_threshold slightly.",
                        "Limit tiebreaker probes to unresolved high-risk beliefs.",
                        "Reduce max_probes_per_failure for easy mechanism tasks.",
                    ],
                    validation_commands=["python -m pytest tests/test_runtime_integration.py -q"],
                    rollback_condition="Reject if final_success_rate or recovery_after_first_failure decreases.",
                )
            )
        for row in failure_rows:
            if row["cluster"] == "task_beyond_model_capability":
                plans.append(
                    ImprovementPlan(
                        title="Prepare ModelCapabilityLimitReport",
                        suspected_module="BaseModel",
                        allowed_automatic=False,
                        rationale="Potential model capability bottleneck requires human trace review.",
                        proposed_changes=["Collect best_of_n evidence, entropy trend, and human-review placeholder."],
                    )
                )
        if not plans and aggregate_metrics.get("final_success_rate", 0.0) >= 1.0 and not failure_rows:
            plans.append(
                ImprovementPlan(
                    title="Increase Dev benchmark discriminativity",
                    suspected_module="BenchmarkDesign",
                    allowed_automatic=False,
                    rationale="All agents and ablations reached 100% on the current Dev subset, so it cannot measure mechanism contribution.",
                    proposed_changes=[
                        "Add tasks where single-pass zip repair is insufficient.",
                        "Add hidden regression-style tests for dtype/API/omitted-belief categories.",
                        "Keep these additions in Dev/Validation only until frozen; do not alter Test Set success criteria.",
                    ],
                    rollback_condition="Reject benchmark changes that alter existing task success criteria or remove difficult tasks.",
                )
            )
        if not plans:
            plans.append(
                ImprovementPlan(
                    title="No automatic patch recommended",
                    suspected_module="ExperimentHarness",
                    allowed_automatic=False,
                    rationale="Current Dev subset met early guardrails or lacks statistically meaningful failures.",
                    proposed_changes=["Scale to a larger Dev/Validation subset before changing behavior."],
                )
            )
        return plans
