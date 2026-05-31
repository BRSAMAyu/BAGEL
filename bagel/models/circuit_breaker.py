"""Per-provider circuit breaker for ModelGateway.

Tracks consecutive failures per provider key.  When the count exceeds a
configurable threshold the circuit *opens* and all further calls are
short-circuited (raising ``CircuitOpenError``).  After a cooldown period the
circuit transitions to *half-open*: a single probe call is allowed; success
closes the circuit, failure re-opens it.

All state is protected by a ``threading.Lock`` so the breaker is safe to use
from concurrent threads.
"""

from __future__ import annotations

import enum
import threading
import time
from dataclasses import dataclass, field
from typing import Any


class CircuitState(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when a call is attempted against an open circuit."""

    def __init__(self, provider_key: str, state: CircuitState, remaining_cooldown: float) -> None:
        self.provider_key = provider_key
        self.state = state
        self.remaining_cooldown = remaining_cooldown
        super().__init__(
            f"circuit is {state.value} for provider '{provider_key}'; "
            f"cooldown remaining {remaining_cooldown:.1f}s"
        )


@dataclass
class CircuitBreaker:
    """Thread-safe circuit breaker for a single provider.

    Parameters
    ----------
    failure_threshold:
        Number of consecutive failures before the circuit opens.
    cooldown_seconds:
        How long (in seconds) the circuit stays open before transitioning to
        half-open.
    half_open_max_probes:
        Number of successful probe calls required in half-open state before
        the circuit fully closes.  Defaults to 1.
    """

    failure_threshold: int = 5
    cooldown_seconds: float = 60.0
    half_open_max_probes: int = 1

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _state: CircuitState = field(default=CircuitState.CLOSED, init=False, repr=False)
    _consecutive_failures: int = field(default=0, init=False, repr=False)
    _opened_at: float = field(default=0.0, init=False, repr=False)
    _half_open_successes: int = field(default=0, init=False, repr=False)
    _on_open: Any = field(default=None, init=False, repr=False)  # optional callback(provider_key, failure_count, cooldown_s)
    _provider_key: str = field(default="", init=False, repr=False)

    # ---- public helpers ---------------------------------------------------

    @property
    def state(self) -> CircuitState:
        """Return current state, lazily transitioning OPEN -> HALF_OPEN."""
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._consecutive_failures

    # ---- core operations --------------------------------------------------

    def allow_request(self) -> bool:
        """Check whether a request should be allowed.

        Returns ``True`` if the caller should proceed, ``False`` if the
        circuit is open and the caller should fall back / fail-fast.
        """
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == CircuitState.CLOSED:
                return True
            if self._state == CircuitState.HALF_OPEN:
                # Allow exactly one probe; further requests are rejected until
                # the probe result is recorded.
                return self._half_open_successes < self.half_open_max_probes
            # OPEN
            return False

    def check_or_raise(self, provider_key: str) -> None:
        """Raise ``CircuitOpenError`` if requests are not allowed."""
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == CircuitState.CLOSED:
                return
            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_successes < self.half_open_max_probes:
                    return
                # All probes succeeded — should have transitioned; treat as closed
                self._transition_closed()
                return
            # OPEN
            remaining = max(0.0, self.cooldown_seconds - (time.monotonic() - self._opened_at))
            raise CircuitOpenError(provider_key, self._state, remaining)

    def record_success(self) -> None:
        """Record a successful call."""
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._half_open_successes += 1
                if self._half_open_successes >= self.half_open_max_probes:
                    self._transition_closed()
            elif self._state == CircuitState.CLOSED:
                self._consecutive_failures = 0

    def record_failure(self) -> None:
        """Record a failed call."""
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                # Probe failed — re-open immediately
                self._transition_open()
                return
            # CLOSED
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold:
                self._transition_open()

    def reset(self) -> None:
        """Force the circuit back to CLOSED (e.g. for admin override)."""
        with self._lock:
            self._transition_closed()

    # ---- internal ---------------------------------------------------------

    def _maybe_transition_to_half_open(self) -> None:
        """Must be called under ``_lock``."""
        if self._state != CircuitState.OPEN:
            return
        elapsed = time.monotonic() - self._opened_at
        if elapsed >= self.cooldown_seconds:
            self._state = CircuitState.HALF_OPEN
            self._half_open_successes = 0

    def _transition_open(self) -> None:
        """Must be called under ``_lock``."""
        self._state = CircuitState.OPEN
        self._opened_at = time.monotonic()
        self._half_open_successes = 0
        # Fire callback outside lock to avoid deadlock risk
        cb = self._on_open
        key = self._provider_key
        failures = self._consecutive_failures
        cooldown = self.cooldown_seconds
        if cb is not None:
            try:
                cb(key, failures, cooldown)
            except Exception:
                pass

    def _transition_closed(self) -> None:
        """Must be called under ``_lock``."""
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._half_open_successes = 0
