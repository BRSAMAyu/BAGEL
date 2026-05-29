from __future__ import annotations

from bagel.optimizer.failure_clusterer import FailureCluster


class ModuleAttributor:
    """Maps observable failure clusters to suspected BAGEL modules."""

    MODULE_BY_CLUSTER: dict[FailureCluster, str] = {
        FailureCluster.SCHEMA_FAILURE: "ModelGateway",
        FailureCluster.EXECUTOR_BAD_BELIEF: "Executor",
        FailureCluster.MISSING_BELIEF: "ShadowGraphProjector",
        FailureCluster.BAD_AUDIT: "Auditor",
        FailureCluster.BAD_EVIDENCE_MATRIX: "EvidenceMatrixBuilder",
        FailureCluster.PROBE_INVALID: "ProbeEngine",
        FailureCluster.PROBE_NOISY: "ProbeEngine",
        FailureCluster.ARBITER_WRONG_DECISION: "Arbiter",
        FailureCluster.SAFE_REVISION_TOO_CONSERVATIVE: "SafeRevisionManager",
        FailureCluster.SAFE_REVISION_TOO_AGGRESSIVE: "SafeRevisionManager",
        FailureCluster.SANDBOX_ENVIRONMENT_ISSUE: "Sandbox",
        FailureCluster.WORKSPACE_MERGE_CONFLICT: "WorkspaceManager",
        FailureCluster.MODEL_JSON_FAILURE: "ModelGateway",
        FailureCluster.TASK_BEYOND_MODEL_CAPABILITY: "BaseModel",
        FailureCluster.BUDGET_EXHAUSTED: "RuntimeOrchestrator",
        FailureCluster.BENCHMARK_ENVIRONMENT_FLAKY: "EvaluationHarness",
        FailureCluster.UNKNOWN: "EvaluationHarness",
    }

    def attribute(self, cluster: str | FailureCluster) -> str:
        if isinstance(cluster, str):
            cluster = FailureCluster(cluster)
        return self.MODULE_BY_CLUSTER.get(cluster, "EvaluationHarness")
