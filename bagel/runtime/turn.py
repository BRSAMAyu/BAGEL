"""Turn lifecycle — state machine for individual agent turns within a run.

Each turn represents one model call → tool execution → feedback cycle.
Turns are the fundamental unit of the agent loop.

State machine:
  QUEUED → EXECUTING → TOOL_CALLS → COMPLETED
                     → FAILED
                     → CANCELLED
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from bagel.schemas.base import new_id


class TurnState(Enum):
    QUEUED = "queued"
    EXECUTING = "executing"
    TOOL_CALLS = "tool_calls"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ToolCallRecord:
    """Record of a single tool call within a turn."""
    tool_name: str
    tool_input: dict[str, Any]
    started_at: float
    finished_at: float = 0.0
    success: bool = False
    output_hash: str = ""
    duration_ms: int = 0
    error: str = ""


@dataclass
class TurnContext:
    """Full context for a single agent turn.

    Tracks the turn state, model call, tool executions, and outcomes.
    """
    turn_id: str = ""
    run_id: str = ""
    turn_number: int = 0
    state: TurnState = TurnState.QUEUED
    started_at: float = 0.0
    finished_at: float = 0.0
    model_id: str = ""
    model_provider: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    is_fallback: bool = False
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    error_type: str = ""
    error_message: str = ""
    cancellation_reason: str = ""

    def __post_init__(self):
        if not self.turn_id:
            self.turn_id = new_id("turn")

    @property
    def duration_ms(self) -> int:
        if self.finished_at and self.started_at:
            return int((self.finished_at - self.started_at) * 1000)
        if self.started_at:
            return int((time.time() - self.started_at) * 1000)
        return 0

    @property
    def is_terminal(self) -> bool:
        return self.state in (TurnState.COMPLETED, TurnState.FAILED, TurnState.CANCELLED)

    def start(self) -> None:
        self.state = TurnState.EXECUTING
        self.started_at = time.time()

    def enter_tool_execution(self) -> None:
        self.state = TurnState.TOOL_CALLS

    def complete(self) -> None:
        self.state = TurnState.COMPLETED
        self.finished_at = time.time()

    def fail(self, error_type: str, message: str = "") -> None:
        self.state = TurnState.FAILED
        self.error_type = error_type
        self.error_message = message
        self.finished_at = time.time()

    def cancel(self, reason: str = "") -> None:
        self.state = TurnState.CANCELLED
        self.cancellation_reason = reason
        self.finished_at = time.time()

    def add_tool_call(self, record: ToolCallRecord) -> None:
        self.tool_calls.append(record)

    def set_model_stats(
        self,
        model_id: str,
        provider: str,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
        is_fallback: bool = False,
    ) -> None:
        self.model_id = model_id
        self.model_provider = provider
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out
        self.cost_usd = cost_usd
        self.is_fallback = is_fallback

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn_id": self.turn_id,
            "run_id": self.run_id,
            "turn_number": self.turn_number,
            "state": self.state.value,
            "duration_ms": self.duration_ms,
            "model_id": self.model_id,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "cost_usd": self.cost_usd,
            "is_fallback": self.is_fallback,
            "tool_calls": len(self.tool_calls),
            "error_type": self.error_type,
        }


class TurnManager:
    """Manages turns within a run.

    Ensures:
    - Sequential turn numbering
    - Only one active turn at a time (session busy guard)
    - Turn history for inspection
    """

    def __init__(self, run_id: str = "") -> None:
        self._run_id = run_id
        self._turns: list[TurnContext] = []
        self._current: TurnContext | None = None

    @property
    def current(self) -> TurnContext | None:
        return self._current

    @property
    def all_turns(self) -> list[TurnContext]:
        return list(self._turns)

    @property
    def completed_turns(self) -> list[TurnContext]:
        return [t for t in self._turns if t.state == TurnState.COMPLETED]

    @property
    def total_tokens(self) -> int:
        return sum(t.tokens_in + t.tokens_out for t in self._turns)

    @property
    def total_cost(self) -> float:
        return sum(t.cost_usd for t in self._turns)

    def begin_turn(self) -> TurnContext:
        """Start a new turn. Raises if a turn is already active."""
        if self._current and not self._current.is_terminal:
            raise RuntimeError(
                f"Cannot start new turn: turn {self._current.turn_id} "
                f"is still {self._current.state.value}"
            )
        turn = TurnContext(
            run_id=self._run_id,
            turn_number=len(self._turns) + 1,
        )
        turn.start()
        self._current = turn
        self._turns.append(turn)
        return turn

    def end_turn(self, state: TurnState, **kwargs: Any) -> TurnContext:
        """End the current turn with the given state."""
        if not self._current:
            raise RuntimeError("No active turn to end")
        if state == TurnState.COMPLETED:
            self._current.complete()
        elif state == TurnState.FAILED:
            self._current.fail(
                kwargs.get("error_type", "unknown"),
                kwargs.get("message", ""),
            )
        elif state == TurnState.CANCELLED:
            self._current.cancel(kwargs.get("reason", ""))
        else:
            raise ValueError(f"Cannot end turn with state {state.value}")
        finished = self._current
        self._current = None
        return finished

    def cancel_active(self, reason: str = "user_cancelled") -> TurnContext | None:
        """Cancel the active turn if one exists."""
        if not self._current or self._current.is_terminal:
            return None
        self._current.cancel(reason)
        finished = self._current
        self._current = None
        return finished

    def summary(self) -> dict[str, Any]:
        return {
            "run_id": self._run_id,
            "total_turns": len(self._turns),
            "completed": len(self.completed_turns),
            "total_tokens": self.total_tokens,
            "total_cost_usd": self.total_cost,
            "fallback_turns": sum(1 for t in self._turns if t.is_fallback),
            "failed_turns": sum(1 for t in self._turns if t.state == TurnState.FAILED),
        }
