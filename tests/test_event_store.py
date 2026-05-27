from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.event_store.events import REQUIRED_EVENT_TYPES
import pytest


def test_append_and_replay_event(tmp_path):
    store = SQLiteEventStore(tmp_path / "events.sqlite")
    store.append_event("run1", "task1", 0, "TaskStarted", {"ok": True}, actor="test")
    events = store.list_events("run1")
    assert len(events) == 1
    assert events[0].event_type == "TaskStarted"
    assert events[0].payload == {"ok": True}
    store.close()


def test_required_event_registry_is_complete():
    assert "SignalQualityLabeled" in REQUIRED_EVENT_TYPES
    assert "BeliefRetired" in REQUIRED_EVENT_TYPES
    assert "BeliefStaled" in REQUIRED_EVENT_TYPES
    assert len(REQUIRED_EVENT_TYPES) == 26


def test_unknown_event_is_rejected(tmp_path):
    store = SQLiteEventStore(tmp_path / "events.sqlite")
    with pytest.raises(ValueError):
        store.append_event("run1", "task1", 0, "UnknownEvent", {})
    store.close()
