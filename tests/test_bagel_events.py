"""Tests for bagel.runtime.events — BagelEvent schema and BagelEventStream."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_run_events(run_id: str = "r1") -> list[BagelEvent]:
    turn_id = f"turn-{run_id}"
    return [
        RunStarted(run_id=run_id, task_id="t1", model="gpt-4o", mode="autonomous"),
        TurnStarted(turn_id=turn_id, run_id=run_id),
        ToolQueued(turn_id=turn_id, tool_name="str_replace", tool_input_hash="abc123"),
        ToolStarted(turn_id=turn_id, tool_name="str_replace"),
        ToolFinished(
            turn_id=turn_id,
            tool_name="str_replace",
            success=True,
            output_hash="def456",
            duration_ms=120,
        ),
        RunFinished(
            run_id=run_id,
            exit_status="success",
            total_cost=0.042,
            total_tokens=8000,
            duration_s=12.5,
        ),
    ]


# ---------------------------------------------------------------------------
# Event creation & serialization
# ---------------------------------------------------------------------------


class TestEventCreation:
    def test_type_auto_set(self) -> None:
        ev = RunStarted(run_id="r1", task_id="t1", model="m", mode="auto")
        assert ev.type == "RunStarted"

    def test_timestamp_auto_set(self) -> None:
        before = datetime.now(timezone.utc)
        ev = TurnStarted(turn_id="t1", run_id="r1")
        after = datetime.now(timezone.utc)
        assert before <= ev.timestamp <= after

    def test_all_event_types_have_correct_type_field(self) -> None:
        cases = [
            (RunStarted, dict(run_id="r", task_id="t", model="m", mode="auto")),
            (RunFinished, dict(run_id="r", exit_status="ok", total_cost=0.0, total_tokens=0, duration_s=0.0)),
            (RunFailed, dict(run_id="r", error_type="TimeoutError", error_msg="timed out")),
            (TurnStarted, dict(turn_id="t", run_id="r")),
            (ModelStreamDelta, dict(turn_id="t", delta_text="hello", thinking_text="")),
            (ToolQueued, dict(turn_id="t", tool_name="bash", tool_input_hash="h")),
            (ToolStarted, dict(turn_id="t", tool_name="bash")),
            (ToolFinished, dict(turn_id="t", tool_name="bash", success=True, output_hash="h", duration_ms=100)),
            (PermissionRequested, dict(turn_id="t", tool_name="bash", input_summary="rm -rf /")),
            (PermissionResolved, dict(turn_id="t", tool_name="bash", decision="deny", source="policy")),
            (ContextCompacted, dict(run_id="r", turn_id="t", reason="token_limit", before_tokens=100, after_tokens=50, compression_ratio=0.5)),
            (CheckpointWritten, dict(run_id="r", turn_id="t", path="/tmp/ck.json")),
            (RecoveryAttempted, dict(run_id="r", turn_id="t", error_type="OSError", strategy="retry")),
            (FallbackModelUsed, dict(run_id="r", original_model="gpt-4o", fallback_model="gpt-4o-mini", reason="rate_limit")),
            (EvidenceUpdated, dict(run_id="r", belief_id="b1", signal_id="s1", evidence_value=0.8)),
            (SafeRevisionTriggered, dict(run_id="r", belief_id="b1", revision_id="rev1", is_safe=True)),
        ]
        for cls, kwargs in cases:
            ev = cls(**kwargs)
            assert ev.type == cls.__name__, f"{cls.__name__}.type should be auto-set"

    def test_model_dump_produces_clean_dict(self) -> None:
        ev = RunStarted(run_id="r1", task_id="t1", model="gpt-4o", mode="auto")
        d = ev.model_dump(mode="json")
        assert isinstance(d, dict)
        assert d["type"] == "RunStarted"
        assert d["run_id"] == "r1"
        assert "timestamp" in d

    def test_json_round_trip(self) -> None:
        original = ToolFinished(
            turn_id="t1", tool_name="edit", success=True, output_hash="h", duration_ms=42
        )
        serialized = json.dumps(original.model_dump(mode="json"), default=str)
        deserialized = json.loads(serialized)
        assert deserialized["type"] == "ToolFinished"
        assert deserialized["success"] is True
        assert deserialized["duration_ms"] == 42

    def test_run_failed_optional_checkpoint(self) -> None:
        ev = RunFailed(run_id="r", error_type="Err", error_msg="boom")
        assert ev.last_checkpoint_turn is None
        d = ev.model_dump(mode="json")
        assert d["last_checkpoint_turn"] is None

    def test_run_failed_with_checkpoint(self) -> None:
        ev = RunFailed(run_id="r", error_type="Err", error_msg="boom", last_checkpoint_turn=5)
        assert ev.last_checkpoint_turn == 5


# ---------------------------------------------------------------------------
# BagelEventStream
# ---------------------------------------------------------------------------


class TestBagelEventStream:
    def test_append_and_replay(self) -> None:
        stream = BagelEventStream()
        events = _make_run_events("run-42")
        for ev in events:
            stream.append(ev)

        replayed = stream.replay("run-42")
        assert len(replayed) == len(events)
        assert all(getattr(e, "run_id", None) == "run-42" or hasattr(e, "turn_id") for e in replayed)

    def test_replay_filters_by_run_id(self) -> None:
        stream = BagelEventStream()
        for ev in _make_run_events("run-a"):
            stream.append(ev)
        for ev in _make_run_events("run-b"):
            stream.append(ev)

        assert len(stream.replay("run-a")) == 6
        assert len(stream.replay("run-b")) == 6
        assert len(stream.replay("run-c")) == 0

    def test_all_events(self) -> None:
        stream = BagelEventStream()
        for ev in _make_run_events("r1"):
            stream.append(ev)
        assert len(stream.all_events()) == 6

    def test_clear(self) -> None:
        stream = BagelEventStream()
        stream.append(RunStarted(run_id="r", task_id="t", model="m", mode="auto"))
        stream.clear()
        assert len(stream.all_events()) == 0

    def test_dump_json_round_trip(self) -> None:
        stream = BagelEventStream()
        for ev in _make_run_events("r1"):
            stream.append(ev)

        raw = stream.dump_json()
        data = json.loads(raw)
        assert len(data) == 6
        assert data[0]["type"] == "RunStarted"
        assert data[-1]["type"] == "RunFinished"

    def test_dump_returns_dicts(self) -> None:
        stream = BagelEventStream()
        stream.append(RunStarted(run_id="r", task_id="t", model="m", mode="auto"))
        dicts = stream.dump()
        assert len(dicts) == 1
        assert isinstance(dicts[0], dict)
        assert dicts[0]["type"] == "RunStarted"


# ---------------------------------------------------------------------------
# Backward-compatible import via package __init__
# ---------------------------------------------------------------------------


class TestPackageImport:
    def test_import_from_runtime_package(self) -> None:
        from bagel.runtime import BagelEvent as BE
        from bagel.runtime import BagelEventStream as BES
        from bagel.runtime import RunStarted as RS

        assert BE is BagelEvent
        assert BES is BagelEventStream
        assert RS is RunStarted

    def test_bagel_runtime_import_still_works(self) -> None:
        """The existing ``from bagel.runtime import BagelRuntime`` must still resolve."""
        from bagel.runtime import BagelRuntime

        assert BagelRuntime is not None
