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
from bagel.runtime.turn import TurnContext, TurnManager, TurnState
from bagel.runtime.recovery import RecoveryAction, RecoveryDecision, RecoveryEngine, RecoveryPolicy
from bagel.runtime.checkpoints import Checkpoint, CheckpointManager
from bagel.runtime.reducers import reduce_run_summary, reduce_cost_breakdown, reduce_tool_stats, reduce_fig_snapshot
from bagel.runtime.observability import MetricsCollector, get_metrics_collector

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
    "TurnContext",
    "TurnManager",
    "TurnState",
    "RecoveryAction",
    "RecoveryDecision",
    "RecoveryEngine",
    "RecoveryPolicy",
    "Checkpoint",
    "CheckpointManager",
    "reduce_run_summary",
    "reduce_cost_breakdown",
    "reduce_tool_stats",
    "reduce_fig_snapshot",
    "MetricsCollector",
    "get_metrics_collector",
]
