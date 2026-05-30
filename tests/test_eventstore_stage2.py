"""Tests for Stage 2 EventStore hardening: indexes, UPSERT, migration, integrity."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.schemas.base import EventRecord, new_id, utc_ms


def _store(tmp_path: Path) -> SQLiteEventStore:
    return SQLiteEventStore(tmp_path / "test.sqlite")


def _event(run_id: str = "run_test", task_id: str = "task_1", event_type: str = "TaskStarted") -> EventRecord:
    return EventRecord(
        run_id=run_id,
        task_id=task_id,
        graph_version=1,
        event_type=event_type,
        payload={"test": True},
    )


class TestIndexes:
    def test_indexes_created(self, tmp_path):
        store = _store(tmp_path)
        rows = store.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
        ).fetchall()
        index_names = {row["name"] for row in rows}
        assert "idx_events_run_id" in index_names
        assert "idx_nodes_run_id" in index_names
        assert "idx_edges_run_id" in index_names
        store.close()

    def test_query_uses_index(self, tmp_path):
        store = _store(tmp_path)
        for i in range(5):
            store.append(_event(run_id=f"run_{i}"))
        plan = store.conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM events WHERE run_id = 'run_3'"
        ).fetchall()
        plan_text = " ".join(row["detail"] for row in plan)
        assert "idx_events_run" in plan_text
        store.close()


class TestUpsert:
    def test_persist_node_upsert_no_crash(self, tmp_path):
        store = _store(tmp_path)
        store.persist_node("run_1", "task_1", 1, "node_a", "belief", "nominal", {"v": 1})
        store.persist_node("run_1", "task_1", 2, "node_a", "belief", "attributed", {"v": 2})
        row = store.conn.execute("SELECT status, graph_version FROM nodes WHERE node_id = 'node_a'").fetchone()
        assert row["status"] == "attributed"
        assert row["graph_version"] == 2
        count = store.conn.execute("SELECT COUNT(*) as c FROM nodes WHERE node_id = 'node_a'").fetchone()["c"]
        assert count == 1
        store.close()

    def test_persist_node_creates_when_missing(self, tmp_path):
        store = _store(tmp_path)
        store.persist_node("run_1", "task_1", 1, "node_new", "action", "pending", {"x": 1})
        row = store.conn.execute("SELECT node_id FROM nodes WHERE node_id = 'node_new'").fetchone()
        assert row is not None
        store.close()


class TestMigration:
    def test_schema_version(self, tmp_path):
        store = _store(tmp_path)
        version = store.schema_version()
        assert version >= 1
        store.close()

    def test_migration_table_populated(self, tmp_path):
        store = _store(tmp_path)
        rows = store.conn.execute("SELECT version, description FROM schema_migrations").fetchall()
        versions = {row["version"] for row in rows}
        assert 1 in versions
        store.close()

    def test_migration_idempotent(self, tmp_path):
        store = _store(tmp_path)
        store._run_migrations()
        count = store.conn.execute("SELECT COUNT(*) as c FROM schema_migrations WHERE version = 1").fetchone()["c"]
        assert count == 1
        store.close()


class TestIntegrity:
    def test_fresh_db_is_clean(self, tmp_path):
        store = _store(tmp_path)
        report = store.check_integrity()
        assert report["ok"] is True
        assert report["issues"] == []
        store.close()

    def test_stats(self, tmp_path):
        store = _store(tmp_path)
        store.append(_event())
        stats = store.stats()
        assert stats["events"] == 1
        assert stats["nodes"] == 0
        store.close()

    def test_vacuum(self, tmp_path):
        """vacuum() runs WAL checkpoint + optimize + VACUUM and preserves data."""
        store = _store(tmp_path)
        store.append(_event())
        store.append(_event(run_id="run_2"))
        stats_before = store.stats()
        store.vacuum()
        stats_after = store.stats()
        assert stats_after["events"] == stats_before["events"]
        store.close()

    def test_vacuum_reclaims_space_after_deletes(self, tmp_path):
        """vacuum() reduces file size after deleting bulk data."""
        db_path = tmp_path / "test.sqlite"
        store = SQLiteEventStore(db_path)
        # Append many events to inflate the DB
        for i in range(500):
            store.append_event(f"run_{i % 5}", f"task_{i}", i, "TaskStarted", {"n": i})
        store.close()

        import os
        size_before = os.path.getsize(db_path)
        assert size_before > 0

        store = SQLiteEventStore(db_path)
        # Delete most events via truncate-style delete
        store._safe_execute("DELETE FROM events", commit=True)
        store.close()

        store = SQLiteEventStore(db_path)
        store.vacuum()
        store.close()

        size_after = os.path.getsize(db_path)
        assert size_after < size_before, f"Expected {size_after} < {size_before}"

    def test_detects_dangling_edge(self, tmp_path):
        store = _store(tmp_path)
        store.conn.execute(
            "INSERT INTO edges (edge_id, run_id, task_id, graph_version, src_node_id, dst_node_id, edge_type, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("e_1", "run_1", "task_1", 1, "ghost_src", "ghost_dst", "supports", "{}", utc_ms()),
        )
        store.conn.commit()
        report = store.check_integrity()
        assert any("Dangling" in issue for issue in report["issues"])
        store.close()
