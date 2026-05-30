from __future__ import annotations

REQUIRED_EVENT_TYPES: set[str] = {
    "TaskStarted",
    "RepoPrepared",
    "GraphInitialized",
    "BeliefCommitted",
    "BeliefValidated",
    "ActionProposed",
    "ActionExecuted",
    "FeedbackReceived",
    "SignalQualityLabeled",
    "AttributionCycleStarted",
    "ShadowGraphProjected",
    "AuditRequested",
    "AuditCompleted",
    "EvidenceMatrixBuilt",
    "ProbeProposed",
    "ProbeSanityChecked",
    "ProbeExecuted",
    "ArbiterDecisionMade",
    "BeliefRevised",
    "BeliefRetired",
    "BeliefStaled",
    "ActionRegenerated",
    "SafeRevisionChecked",
    "TaskSucceeded",
    "TaskFailed",
    "FinalReportGenerated",
}

EXTENSION_EVENT_TYPES: set[str] = {
    "ModelCallRecorded",
    "IdentityMismatchAlert",
    "ShadowWorkspaceCreated",
    "StaleActionReactivated",
    "RepoMetadataDetected",
    "DependencyInstallDetected",
    "BenchmarkStarted",
    "BenchmarkFinished",
    "BeliefSurvived",
    "BudgetPartitionUpdated",
    "BudgetExhausted",
    "PromptRegistrySnapshot",
    "TiebreakerProbeInconclusive",
    "ModelCallRetried",
    "IterationStarted",
    "IterationEnded",
    "ProbeResultReceived",
    "AutomaticRollbackExecuted",
    "BeliefStaledByStructureConstraint",
    "GracefulShutdownTriggered",
    "CausalBridgeCreated",
    "CondensedSubgraphCreated",
    "FeedbackShiftEstimated",
    "ProbeFamilyUndecidable",
    "ProxyInterventionRecorded",
    "EnvironmentWatchdogTriggered",
    "LazyEvaluationTierSelected",
    "ModelRouted",
}

EVENT_TYPES: set[str] = REQUIRED_EVENT_TYPES | EXTENSION_EVENT_TYPES


def validate_event_type(event_type: str) -> None:
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unregistered BAGEL event type: {event_type}")
