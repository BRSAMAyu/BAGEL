from __future__ import annotations

import hashlib
import json
import time
import uuid
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class EventType(StrEnum):
    """Centralized registry of all event types in the BAGEL runtime."""
    TaskStarted = "TaskStarted"
    RepoPrepared = "RepoPrepared"
    GraphInitialized = "GraphInitialized"
    BeliefCommitted = "BeliefCommitted"
    BeliefValidated = "BeliefValidated"
    ActionProposed = "ActionProposed"
    ActionExecuted = "ActionExecuted"
    FeedbackReceived = "FeedbackReceived"
    SignalQualityLabeled = "SignalQualityLabeled"
    AttributionCycleStarted = "AttributionCycleStarted"
    ShadowGraphProjected = "ShadowGraphProjected"
    AuditRequested = "AuditRequested"
    AuditCompleted = "AuditCompleted"
    EvidenceMatrixBuilt = "EvidenceMatrixBuilt"
    ProbeProposed = "ProbeProposed"
    ProbeSanityChecked = "ProbeSanityChecked"
    ProbeExecuted = "ProbeExecuted"
    ProbeResultReceived = "ProbeResultReceived"
    ArbiterDecisionMade = "ArbiterDecisionMade"
    BeliefRevised = "BeliefRevised"
    BeliefRetired = "BeliefRetired"
    BeliefStaled = "BeliefStaled"
    BeliefSurvived = "BeliefSurvived"
    ActionRegenerated = "ActionRegenerated"
    SafeRevisionChecked = "SafeRevisionChecked"
    TaskSucceeded = "TaskSucceeded"
    TaskFailed = "TaskFailed"
    FinalReportGenerated = "FinalReportGenerated"
    IdentityMismatchAlert = "IdentityMismatchAlert"
    ModelCallRecorded = "ModelCallRecorded"
    PromptRegistrySnapshot = "PromptRegistrySnapshot"
    TiebreakerProbeInconclusive = "TiebreakerProbeInconclusive"
    AutomaticRollbackExecuted = "AutomaticRollbackExecuted"
    ShadowWorkspaceCreated = "ShadowWorkspaceCreated"
    StaleActionReactivated = "StaleActionReactivated"
    RepoMetadataDetected = "RepoMetadataDetected"
    DependencyInstallDetected = "DependencyInstallDetected"
    BenchmarkStarted = "BenchmarkStarted"
    BenchmarkFinished = "BenchmarkFinished"
    BudgetPartitionUpdated = "BudgetPartitionUpdated"
    BudgetExhausted = "BudgetExhausted"
    ModelCallRetried = "ModelCallRetried"
    IterationStarted = "IterationStarted"
    IterationEnded = "IterationEnded"
    CausalBridgeCreated = "CausalBridgeCreated"
    CondensedSubgraphCreated = "CondensedSubgraphCreated"
    FeedbackShiftEstimated = "FeedbackShiftEstimated"
    ProbeFamilyUndecidable = "ProbeFamilyUndecidable"
    GracefulShutdownTriggered = "GracefulShutdownTriggered"
    BeliefStaledByStructureConstraint = "BeliefStaledByStructureConstraint"
    ProxyInterventionRecorded = "ProxyInterventionRecorded"
    EnvironmentWatchdogTriggered = "EnvironmentWatchdogTriggered"
    LazyEvaluationTierSelected = "LazyEvaluationTierSelected"
    ModelRouted = "ModelRouted"


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def utc_ms() -> int:
    return int(time.time() * 1000)


def canonical_json(data: Any) -> str:
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class EventRecord(StrictBaseModel):
    """Record of a single event in the BAGEL event stream.

    The ``event_type`` field accepts any string for backward compatibility,
    but callers should prefer values from :class:`EventType`.
    """
    event_id: str = Field(default_factory=lambda: new_id("evt"))
    run_id: str
    task_id: str
    graph_version: int
    event_type: str
    payload: dict[str, Any]
    created_at: int = Field(default_factory=utc_ms)
    actor: str | None = None
    model_id: str | None = None
    prompt_hash: str | None = None
    output_hash: str | None = None
