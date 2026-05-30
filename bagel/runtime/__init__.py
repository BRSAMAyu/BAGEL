"""Bagel runtime package — agent-loop event stream and core runtime."""

from bagel.runtime._runtime import BagelRuntime
from bagel.runtime._metrics import MetricsMixin
from bagel.runtime._execution import ExecutionMixin
from bagel.runtime._finalization import FinalizationMixin
from bagel.runtime.events import (
    BagelEvent,
    BagelEventStream,
    CheckpointWritten,
    ContextCompacted,
    EvidenceUpdated,
    FallbackModelUsed,
    ModelStreamDelta,
    PermissionRequested,
    PermissionResolved,
    RecoveryAttempted,
    RunFailed,
    RunFinished,
    RunStarted,
    SafeRevisionTriggered,
    ToolFinished,
    ToolQueued,
    ToolStarted,
    TurnStarted,
)

__all__ = [
    "BagelRuntime",
    "MetricsMixin",
    "ExecutionMixin",
    "FinalizationMixin",
    "BagelEvent",
    "BagelEventStream",
    "CheckpointWritten",
    "ContextCompacted",
    "EvidenceUpdated",
    "FallbackModelUsed",
    "ModelStreamDelta",
    "PermissionRequested",
    "PermissionResolved",
    "RecoveryAttempted",
    "RunFailed",
    "RunFinished",
    "RunStarted",
    "SafeRevisionTriggered",
    "ToolFinished",
    "ToolQueued",
    "ToolStarted",
    "TurnStarted",
]
