"""Unified recovery policy — retry, fallback, context, and tool recovery.

Handles all failure modes that can occur during agent execution:
  - Model API errors (429, 5xx, context overflow, auth)
  - Tool execution failures
  - Network disconnections
  - Context budget exceeded

Design principles from reference frameworks:
  - Codex: responses_retry with exponential backoff + jitter
  - Claude Code: fallback model + max output recovery
  - OpenCode: provider-level retry with cancellation awareness
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RecoveryAction(Enum):
    RETRY = "retry"
    FALLBACK_MODEL = "fallback_model"
    COMPACT_AND_RETRY = "compact_and_retry"
    REDUCE_OUTPUT_AND_RETRY = "reduce_output_and_retry"
    AUTH_REFRESH_AND_RETRY = "auth_refresh_and_retry"
    SKIP_AND_CONTINUE = "skip_and_continue"
    FAIL = "fail"


@dataclass
class RecoveryAttempt:
    """Record of a single recovery attempt."""
    action: RecoveryAction
    reason: str
    timestamp: float = field(default_factory=time.time)
    success: bool = False
    details: str = ""


@dataclass
class RecoveryPolicy:
    """Configuration for recovery behavior.

    Attributes
    ----------
    max_retries:
        Maximum retry attempts per failure.
    base_delay_seconds:
        Base delay for exponential backoff.
    max_delay_seconds:
        Maximum delay cap.
    jitter_factor:
        Random jitter factor (0.0-1.0) to add to delay.
    retryable_status_codes:
        HTTP status codes that trigger retry.
    fallback_models:
        Ordered list of fallback model names.
    max_fallback_attempts:
        Maximum consecutive fallback model attempts.
    context_overflow_action:
        What to do when context exceeds model limit.
    auth_retry:
        Whether to retry once after auth failure.
    """
    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    jitter_factor: float = 0.25
    retryable_status_codes: tuple[int, ...] = (429, 500, 502, 503, 504)
    fallback_models: list[str] = field(default_factory=list)
    max_fallback_attempts: int = 2
    context_overflow_action: RecoveryAction = RecoveryAction.COMPACT_AND_RETRY
    auth_retry: bool = True


class RecoveryEngine:
    """Determines and executes recovery actions for failures.

    Usage:
        engine = RecoveryEngine(policy)
        decision = engine.classify(status_code=429, error="rate limited")
        if decision.action == RecoveryAction.RETRY:
            engine.wait_backoff(decision.attempt)
    """

    def __init__(self, policy: RecoveryPolicy | None = None) -> None:
        self.policy = policy or RecoveryPolicy()
        self._history: list[RecoveryAttempt] = []
        self._consecutive_fallbacks = 0

    def classify(
        self,
        *,
        status_code: int | None = None,
        error_type: str = "",
        error_message: str = "",
        attempt: int = 0,
    ) -> RecoveryDecision:
        """Classify a failure and determine the recovery action.

        Priority order:
        1. Auth failure (401) → auth refresh + retry
        2. Context overflow → compact + retry
        3. Rate limit (429) → retry with backoff
        4. Server error (5xx) → retry with backoff
        5. Max retries exceeded → fallback model
        6. No fallback available → fail
        """
        # Auth failure
        if status_code == 401 and self.policy.auth_retry and attempt == 0:
            return RecoveryDecision(
                action=RecoveryAction.AUTH_REFRESH_AND_RETRY,
                reason="authentication failure",
                delay_seconds=0,
                max_attempts=1,
            )

        # Context overflow
        overflow_markers = ("context_length_exceeded", "maximum context length",
                            "too many tokens", "context window")
        if any(m in (error_type + error_message).lower() for m in overflow_markers):
            return RecoveryDecision(
                action=self.policy.context_overflow_action,
                reason="context overflow",
                delay_seconds=0,
                max_attempts=1,
            )

        # Retryable status codes
        if status_code and status_code in self.policy.retryable_status_codes:
            if attempt < self.policy.max_retries:
                delay = self._compute_backoff(attempt)
                return RecoveryDecision(
                    action=RecoveryAction.RETRY,
                    reason=f"retryable status {status_code}",
                    delay_seconds=delay,
                    max_attempts=self.policy.max_retries,
                )

        # Tool execution failure — skip and continue if non-critical
        if "tool" in error_type.lower() and "permission" not in error_message.lower():
            return RecoveryDecision(
                action=RecoveryAction.SKIP_AND_CONTINUE,
                reason="tool execution failure (non-critical)",
                delay_seconds=0,
                max_attempts=1,
            )

        # Max retries exceeded → try fallback model
        if self.policy.fallback_models and self._consecutive_fallbacks < self.policy.max_fallback_attempts:
            fallback = self.policy.fallback_models[
                self._consecutive_fallbacks % len(self.policy.fallback_models)
            ]
            return RecoveryDecision(
                action=RecoveryAction.FALLBACK_MODEL,
                reason="max retries exceeded, switching to fallback",
                delay_seconds=0,
                max_attempts=1,
                fallback_model=fallback,
            )

        # No recovery possible
        return RecoveryDecision(
            action=RecoveryAction.FAIL,
            reason="exhausted all recovery options",
            delay_seconds=0,
            max_attempts=0,
        )

    def wait_backoff(self, attempt: int) -> float:
        """Wait for the computed backoff delay. Returns actual delay."""
        delay = self._compute_backoff(attempt)
        time.sleep(delay)
        return delay

    def record(self, attempt: RecoveryAttempt) -> None:
        """Record a recovery attempt."""
        self._history.append(attempt)
        if attempt.action == RecoveryAction.FALLBACK_MODEL:
            if attempt.success:
                self._consecutive_fallbacks = 0
            else:
                self._consecutive_fallbacks += 1
        elif attempt.action == RecoveryAction.RETRY and attempt.success:
            self._consecutive_fallbacks = 0

    @property
    def history(self) -> list[RecoveryAttempt]:
        return list(self._history)

    def _compute_backoff(self, attempt: int) -> float:
        """Exponential backoff with jitter."""
        delay = min(
            self.policy.base_delay_seconds * (2 ** attempt),
            self.policy.max_delay_seconds,
        )
        jitter = delay * self.policy.jitter_factor * random.random()
        return delay + jitter


@dataclass
class RecoveryDecision:
    """Result of classifying a failure."""
    action: RecoveryAction
    reason: str
    delay_seconds: float
    max_attempts: int
    fallback_model: str = ""

    @property
    def should_retry(self) -> bool:
        return self.action in (
            RecoveryAction.RETRY,
            RecoveryAction.AUTH_REFRESH_AND_RETRY,
            RecoveryAction.COMPACT_AND_RETRY,
            RecoveryAction.REDUCE_OUTPUT_AND_RETRY,
        )

    @property
    def should_fail(self) -> bool:
        return self.action == RecoveryAction.FAIL
