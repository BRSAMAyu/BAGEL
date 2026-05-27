"""ID generation for BAGEL runtime entities."""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from typing import Iterator, Optional

from bagel.schemas.base import new_id

_deterministic = False
_counters: dict[str, Iterator[int]] = {}

# Sequential counter for readable IDs
_counter: dict[str, int] = {}


def _next_id(prefix: str) -> str:
    """Generate readable sequential ID like 'belief_00001'."""
    _counter.setdefault(prefix, 0)
    _counter[prefix] += 1
    return f"{prefix}_{_counter[prefix]:05d}"


@dataclass(frozen=True)
class RunId:
    value: str


@dataclass(frozen=True)
class TaskId:
    value: str


@dataclass(frozen=True)
class NodeId:
    value: str


@dataclass(frozen=True)
class EventId:
    value: str


@dataclass(frozen=True)
class ArtifactId:
    value: str


@dataclass(frozen=True)
class GraphVersion:
    value: int


def make_id(prefix: str) -> str:
    if _deterministic:
        iterator = _counters.setdefault(prefix, count(1))
        return f"{prefix}_{next(iterator):05d}"
    return new_id(prefix)


@contextmanager
def deterministic_ids() -> Iterator[None]:
    global _deterministic, _counters
    previous = _deterministic
    previous_counters = _counters
    _deterministic = True
    _counters = {}
    try:
        yield
    finally:
        _deterministic = previous
        _counters = previous_counters


def new_run_id(deterministic: Optional[str] = None) -> str:
    return deterministic if deterministic else f"run_{uuid.uuid4().hex[:12]}"


def new_task_id(deterministic: Optional[str] = None) -> str:
    return deterministic if deterministic else _next_id("task")


def new_event_id() -> str:
    return f"evt_{uuid.uuid4().hex[:16]}"


def new_belief_id() -> str:
    return _next_id("belief")


def new_action_id() -> str:
    return _next_id("action")


def new_feedback_id() -> str:
    return _next_id("feedback")


def new_probe_id() -> str:
    return _next_id("probe")


def new_snapshot_id() -> str:
    return f"snap_{uuid.uuid4().hex[:10]}"


def new_matrix_id() -> str:
    return _next_id("matrix")


def new_decision_id() -> str:
    return _next_id("decision")


def new_artifact_id() -> str:
    return _next_id("artifact")


def new_edge_id() -> str:
    return f"edge_{uuid.uuid4().hex[:10]}"


def new_probe_result_id() -> str:
    return _next_id("probe_result")


def reset_counters() -> None:
    _counter.clear()
