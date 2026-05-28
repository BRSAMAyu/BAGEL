from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from enum import StrEnum
from pathlib import Path
from typing import Any

from bagel.schemas.task import TaskResult


class FailureCluster(StrEnum):
    SCHEMA_FAILURE = "schema_failure"
    EXECUTOR_BAD_BELIEF = "executor_bad_belief"
    MISSING_BELIEF = "missing_belief"
    BAD_AUDIT = "bad_audit"
    BAD_EVIDENCE_MATRIX = "bad_evidence_matrix"
    PROBE_INVALID = "probe_invalid"
    PROBE_NOISY = "probe_noisy"
    ARBITER_WRONG_DECISION = "arbiter_wrong_decision"
    SAFE_REVISION_TOO_CONSERVATIVE = "safe_revision_too_conservative"
    SAFE_REVISION_TOO_AGGRESSIVE = "safe_revision_too_aggressive"
    SANDBOX_ENVIRONMENT_ISSUE = "sandbox_environment_issue"
    WORKSPACE_MERGE_CONFLICT = "workspace_merge_conflict"
    MODEL_JSON_FAILURE = "model_json_failure"
    TASK_BEYOND_MODEL_CAPABILITY = "task_beyond_model_capability"
    BUDGET_EXHAUSTED = "budget_exhausted"
    BENCHMARK_ENVIRONMENT_FLAKY = "benchmark_environment_flaky"
    UNKNOWN = "unknown"


class FailureClusterer:
    """Assigns failed task results to observable failure clusters."""

    def cluster_results(self, results: list[TaskResult]) -> dict[str, list[TaskResult]]:
        clusters: dict[str, list[TaskResult]] = defaultdict(list)
        for result in results:
            if result.success:
                continue
            clusters[self.cluster_result(result).value].append(result)
        return dict(clusters)

    def cluster_result(self, result: TaskResult) -> FailureCluster:
        metrics = result.metrics
        event_counts = self._event_counts(result)
        baseline_kind = str(metrics.get("baseline_kind", ""))
        if metrics.get("controlled_mechanism_oracle_denied"):
            if "probe" in baseline_kind:
                return FailureCluster.PROBE_INVALID
            if "omitted" in baseline_kind:
                return FailureCluster.MISSING_BELIEF
            if "safe_revision" in baseline_kind:
                return FailureCluster.SAFE_REVISION_TOO_AGGRESSIVE
            if "linear_evidence" in baseline_kind:
                return FailureCluster.BAD_EVIDENCE_MATRIX
            return FailureCluster.EXECUTOR_BAD_BELIEF
        if not event_counts and baseline_kind in {
            "single_pass",
            "react",
            "reflexion",
            "fixed_multi_agent",
            "best_of_n",
            "best_of_n_verifier",
        }:
            return FailureCluster.EXECUTOR_BAD_BELIEF
        if metrics.get("budget_exhausted") or event_counts.get("BudgetExhausted", 0) > 0:
            return FailureCluster.BUDGET_EXHAUSTED
        if metrics.get("schema_validation_failure_rate", 0.0) > 0:
            return FailureCluster.SCHEMA_FAILURE
        if metrics.get("noisy_probe_rate", 0.0) >= 0.5:
            return FailureCluster.PROBE_NOISY
        if event_counts.get("ModelCallRecorded", 0) == 0 and metrics.get("token_cost", 0) > 0:
            return FailureCluster.MODEL_JSON_FAILURE
        if event_counts.get("ProbeSanityChecked", 0) > event_counts.get("ProbeExecuted", 0) + 2:
            return FailureCluster.PROBE_INVALID
        if event_counts.get("EvidenceMatrixBuilt", 0) == 0 and event_counts.get("FeedbackReceived", 0) > 0:
            return FailureCluster.BAD_EVIDENCE_MATRIX
        if event_counts.get("AuditCompleted", 0) == 0 and event_counts.get("AttributionCycleStarted", 0) > 0:
            return FailureCluster.BAD_AUDIT
        if event_counts.get("ArbiterDecisionMade", 0) > 0 and event_counts.get("BeliefRevised", 0) == 0:
            return FailureCluster.ARBITER_WRONG_DECISION
        if metrics.get("regression_breakage_rate", 0.0) > 0:
            return FailureCluster.SAFE_REVISION_TOO_AGGRESSIVE
        if "environment_error" in json.dumps(metrics):
            return FailureCluster.SANDBOX_ENVIRONMENT_ISSUE
        if metrics.get("model_capability_suspected"):
            return FailureCluster.TASK_BEYOND_MODEL_CAPABILITY
        return FailureCluster.UNKNOWN

    def _event_counts(self, result: TaskResult) -> dict[str, int]:
        if not result.events_path:
            return {}
        path = Path(result.events_path)
        if not path.exists():
            return {}
        try:
            with sqlite3.connect(path) as conn:
                return dict(conn.execute("select event_type, count(*) from events group by event_type"))
        except sqlite3.Error:
            return {}
