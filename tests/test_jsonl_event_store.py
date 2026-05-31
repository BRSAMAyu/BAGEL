"""Tests for the JSONL append-only event store (bagel.runtime.event_store)."""
import json
import threading

import pytest

from bagel.runtime.event_store import EventStore


@pytest.fixture
def store(tmp_path):
    return EventStore(runs_dir=tmp_path)


def _event(type_: str, run_id: str = "r1", **kw) -> dict:
    return {"type": type_, "run_id": run_id, **kw}


class TestEventStoreAppend:
    def test_append_creates_file(self, store):
        store.append("r1", _event("RunStarted"))
        path = store._events_path("r1")
        assert path.exists()

    def test_append_stores_event(self, store):
        store.append("r1", _event("RunStarted"))
        events = store.load("r1")
        assert len(events) == 1
        assert events[0]["type"] == "RunStarted"

    def test_append_multiple_events(self, store):
        for i in range(5):
            store.append("r1", _event("TurnStarted", turn_id=f"t{i}"))
        events = store.load("r1")
        assert len(events) == 5

    def test_append_batch(self, store):
        events = [_event("ToolStarted", tool_name=f"tool{i}") for i in range(3)]
        store.append_batch("r1", events)
        loaded = store.load("r1")
        assert len(loaded) == 3

    def test_append_to_different_runs(self, store):
        store.append("r1", _event("RunStarted", run_id="r1"))
        store.append("r2", _event("RunStarted", run_id="r2"))
        assert len(store.load("r1")) == 1
        assert len(store.load("r2")) == 1


class TestEventStoreLoad:
    def test_load_nonexistent_run(self, store):
        assert store.load("nonexistent") == []

    def test_load_returns_copy(self, store):
        store.append("r1", _event("RunStarted"))
        events = store.load("r1")
        events.append({"extra": True})
        assert len(store.load("r1")) == 1

    def test_load_skips_corrupt_lines(self, store):
        path = store._ensure_dir("r1") / "events.jsonl"
        with open(path, "w") as f:
            f.write('{"type": "RunStarted", "run_id": "r1"}\n')
            f.write('CORRUPT LINE\n')
            f.write('{"type": "RunFinished", "run_id": "r1"}\n')
        events = store.load("r1")
        assert len(events) == 2
        assert events[0]["type"] == "RunStarted"
        assert events[1]["type"] == "RunFinished"


class TestEventStoreQuery:
    def test_last_event_of_type(self, store):
        store.append("r1", _event("RunStarted"))
        store.append("r1", _event("TurnStarted", turn_id="t1"))
        store.append("r1", _event("TurnStarted", turn_id="t2"))
        result = store.last_event_of_type("r1", "TurnStarted")
        assert result["turn_id"] == "t2"

    def test_last_event_of_type_not_found(self, store):
        store.append("r1", _event("RunStarted"))
        assert store.last_event_of_type("r1", "CheckpointWritten") is None

    def test_last_checkpoint(self, store):
        store.append("r1", _event("CheckpointWritten", path="/tmp/cp1.json"))
        store.append("r1", _event("ToolStarted"))
        store.append("r1", _event("CheckpointWritten", path="/tmp/cp2.json"))
        result = store.last_checkpoint("r1")
        assert result["path"] == "/tmp/cp2.json"

    def test_list_runs(self, store):
        store.append("r1", _event("RunStarted", run_id="r1"))
        store.append("r2", _event("RunStarted", run_id="r2"))
        runs = store.list_runs()
        assert "r1" in runs
        assert "r2" in runs

    def test_list_runs_empty(self, store):
        assert store.list_runs() == []

    def test_run_stats(self, store):
        store.append("r1", _event("RunStarted"))
        store.append("r1", {"type": "ModelCallFinished", "cost_usd": 0.01, "token_in": 100, "token_out": 50})
        stats = store.run_stats("r1")
        assert stats["event_count"] == 2
        assert stats["total_cost_usd"] > 0
        assert stats["total_tokens"] > 0

    def test_run_stats_empty(self, store):
        stats = store.run_stats("nonexistent")
        assert stats["event_count"] == 0


class TestEventStoreExport:
    def test_export_json(self, store):
        store.append("r1", _event("RunStarted"))
        result = store.export_json("r1")
        parsed = json.loads(result)
        assert isinstance(parsed, list)
        assert len(parsed) == 1

    def test_export_roundtrip(self, store):
        events = [_event("RunStarted"), _event("RunFinished", total_cost=0.05, total_tokens=1000)]
        for e in events:
            store.append("r1", e)
        exported = store.export_json("r1")
        parsed = json.loads(exported)
        assert len(parsed) == 2
        assert parsed[1]["total_cost"] == 0.05


class TestEventStoreCache:
    def test_clear_cache_specific(self, store):
        store.append("r1", _event("RunStarted"))
        store.append("r2", _event("RunStarted"))
        store.clear_cache("r1")
        assert "r2" in store._cache
        assert "r1" not in store._cache
        assert len(store.load("r1")) == 1

    def test_clear_cache_all(self, store):
        store.append("r1", _event("RunStarted"))
        store.append("r2", _event("RunStarted"))
        store.clear_cache()
        assert len(store._cache) == 0


class TestEventStoreThreadSafety:
    def test_concurrent_appends(self, store):
        errors = []

        def writer(run_id, n):
            try:
                for i in range(10):
                    store.append(run_id, _event("Event", index=i))
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(f"r{i}", 10)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        for i in range(4):
            assert len(store.load(f"r{i}")) == 10
