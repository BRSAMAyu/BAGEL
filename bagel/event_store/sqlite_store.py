from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from bagel.event_store.events import validate_event_type
from bagel.schemas.base import EventRecord, canonical_json, sha256_file, utc_ms


SCHEMA = """
PRAGMA journal_mode=WAL;

-- The events table is the immutable, append-only source of truth for the
-- entire BAGEL run.  Every state transition must be recorded here first.

CREATE TABLE IF NOT EXISTS events (
  event_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  event_type TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  actor TEXT,
  model_id TEXT,
  prompt_hash TEXT,
  output_hash TEXT
);

-- Nodes, edges, artifacts, and snapshots are derived materialized views
-- that can be fully reconstructed from the immutable events table via
-- ``rebuild_from_events()``.  They use UPSERT semantics for write
-- efficiency but are NOT the source of truth.

CREATE TABLE IF NOT EXISTS nodes (
  node_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  node_type TEXT NOT NULL,
  status TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS edges (
  edge_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  src_node_id TEXT NOT NULL,
  dst_node_id TEXT NOT NULL,
  edge_type TEXT NOT NULL,
  payload_json TEXT,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
  artifact_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  artifact_type TEXT NOT NULL,
  path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  metadata_json TEXT,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
  snapshot_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  serialized_graph_path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at INTEGER NOT NULL,
  description TEXT NOT NULL
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id, created_at);
CREATE INDEX IF NOT EXISTS idx_events_run_version ON events(run_id, graph_version);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_nodes_run_id ON nodes(run_id, node_id);
CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(node_type);
CREATE INDEX IF NOT EXISTS idx_edges_run_id ON edges(run_id, src_node_id, dst_node_id);
CREATE INDEX IF NOT EXISTS idx_edges_type ON edges(edge_type);
CREATE INDEX IF NOT EXISTS idx_artifacts_run_id ON artifacts(run_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_run_id ON snapshots(run_id, graph_version);
"""

MIGRATIONS = [
    (1, "add_indexes_and_migration_table", INDEXES),
]


class SQLiteEventStore:
    SCHEMA_VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.conn = sqlite3.connect(self.path, timeout=10.0)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA busy_timeout=5000")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.executescript(SCHEMA)
            self.conn.commit()
            self._run_migrations()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as exc:
            raise RuntimeError(f"Corrupted event store at {path}: {exc}") from exc

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def _run_migrations(self) -> None:
        """Apply forward-only migrations that haven't been applied yet."""
        applied = set()
        try:
            rows = self.conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied = {row["version"] for row in rows}
        except sqlite3.OperationalError:
            pass
        for version, description, sql in MIGRATIONS:
            if version not in applied:
                self.conn.executescript(sql)
                self.conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at, description) VALUES (?, ?, ?)",
                    (version, utc_ms(), description),
                )
                self.conn.commit()

    def schema_version(self) -> int:
        try:
            row = self.conn.execute("SELECT MAX(version) as v FROM schema_migrations").fetchone()
            return row["v"] if row and row["v"] is not None else 0
        except sqlite3.OperationalError:
            return 0

    def check_integrity(self) -> dict[str, Any]:
        """Run integrity checks and return a report."""
        report: dict[str, Any] = {"ok": True, "issues": []}

        # SQLite integrity check
        try:
            result = self.conn.execute("PRAGMA integrity_check").fetchone()
            if result["integrity_check"] != "ok":
                report["ok"] = False
                report["issues"].append(f"SQLite integrity: {result['integrity_check']}")
        except Exception as exc:
            report["ok"] = False
            report["issues"].append(f"Integrity check error: {exc}")

        # Event counts by run
        try:
            rows = self.conn.execute(
                "SELECT run_id, COUNT(*) as cnt FROM events GROUP BY run_id"
            ).fetchall()
            report["event_counts"] = {row["run_id"]: row["cnt"] for row in rows}
        except Exception:
            pass

        # Orphan nodes (nodes whose run_id has no events)
        try:
            orphans = self.conn.execute("""
                SELECT COUNT(*) as cnt FROM nodes n
                WHERE NOT EXISTS (SELECT 1 FROM events e WHERE e.run_id = n.run_id)
            """).fetchone()
            if orphans["cnt"] > 0:
                report["issues"].append(f"Orphan nodes: {orphans['cnt']}")
        except Exception:
            pass

        # Dangling edges (edges referencing non-existent nodes)
        try:
            dangling = self.conn.execute("""
                SELECT COUNT(*) as cnt FROM edges e
                WHERE NOT EXISTS (SELECT 1 FROM nodes n WHERE n.node_id = e.src_node_id)
                   OR NOT EXISTS (SELECT 1 FROM nodes n WHERE n.node_id = e.dst_node_id)
            """).fetchone()
            if dangling["cnt"] > 0:
                report["issues"].append(f"Dangling edges: {dangling['cnt']}")
        except Exception:
            pass

        # Snapshot consistency
        try:
            snap_count = self.conn.execute("SELECT COUNT(*) as cnt FROM snapshots").fetchone()["cnt"]
            report["snapshot_count"] = snap_count
        except Exception:
            pass

        if report["issues"]:
            report["ok"] = False
        return report

    def stats(self) -> dict[str, int]:
        """Return table row counts."""
        counts: dict[str, int] = {}
        for table in ("events", "nodes", "edges", "artifacts", "snapshots"):
            try:
                row = self.conn.execute(f"SELECT COUNT(*) as cnt FROM {table}").fetchone()
                counts[table] = row["cnt"]
            except Exception:
                counts[table] = -1
        return counts

    def vacuum(self) -> None:
        """Run PRAGMA wal_checkpoint(TRUNCATE), PRAGMA optimize, and VACUUM to compact the database.

        This is the recommended maintenance routine for WAL-mode SQLite databases.
        WAL checkpoint first syncs WAL data to the main database file, then
        optimize updates query planner statistics, and VACUUM rebuilds the DB
        to reclaim unused pages.
        """
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.conn.execute("PRAGMA optimize")
        self.conn.execute("VACUUM")

    def _safe_execute(self, sql: str, params: tuple = (), *, commit: bool = False) -> sqlite3.Cursor | None:
        try:
            cur = self.conn.execute(sql, params)
            if commit:
                self.conn.commit()
            return cur
        except sqlite3.OperationalError as exc:
            self.conn.rollback()
            if "disk" in str(exc).lower() or "full" in str(exc).lower():
                raise RuntimeError(f"Disk error in event store: {exc}") from exc
            raise
        except sqlite3.DatabaseError as exc:
            self.conn.rollback()
            raise RuntimeError(f"Database error in event store: {exc}") from exc
        except Exception:
            self.conn.rollback()
            raise

    def append(self, event: EventRecord) -> EventRecord:
        validate_event_type(event.event_type)
        self._safe_execute(
            """
            INSERT INTO events (
              event_id, run_id, task_id, graph_version, event_type, payload_json,
              created_at, actor, model_id, prompt_hash, output_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.run_id,
                event.task_id,
                event.graph_version,
                event.event_type,
                canonical_json(event.payload),
                event.created_at,
                event.actor,
                event.model_id,
                event.prompt_hash,
                event.output_hash,
            ),
            commit=True,
        )
        return event

    def append_event(
        self,
        run_id: str,
        task_id: str,
        graph_version: int,
        event_type: str,
        payload: dict[str, Any],
        actor: str | None = None,
        model_id: str | None = None,
        prompt_hash: str | None = None,
        output_hash: str | None = None,
    ) -> EventRecord:
        return self.append(
            EventRecord(
                run_id=run_id,
                task_id=task_id,
                graph_version=graph_version,
                event_type=event_type,
                payload=payload,
                actor=actor,
                model_id=model_id,
                prompt_hash=prompt_hash,
                output_hash=output_hash,
            )
        )

    def list_events(self, run_id: str | None = None) -> list[EventRecord]:
        if run_id:
            rows = self._safe_execute("SELECT * FROM events WHERE run_id = ? ORDER BY created_at, rowid", (run_id,)).fetchall()
        else:
            rows = self._safe_execute("SELECT * FROM events ORDER BY created_at, rowid").fetchall()
        return [self._row_to_event(row) for row in rows]

    def load_events_until(self, run_id: str, graph_version: int) -> list[EventRecord]:
        rows = self._safe_execute(
            "SELECT * FROM events WHERE run_id = ? AND graph_version <= ? ORDER BY created_at, rowid",
            (run_id, graph_version),
        ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def export_jsonl(self, run_id: str, path: Path) -> Path:
        """Export all events for a run as JSONL.

        Returns the path to the written file for chaining / assertion convenience.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for event in self.list_events(run_id):
                handle.write(event.model_dump_json() + "\n")
        return path

    def persist_node(self, run_id: str, task_id: str, graph_version: int, node_id: str, node_type: str, status: str, payload: dict[str, Any]) -> None:
        now = utc_ms()
        self._safe_execute(
            """INSERT INTO nodes (node_id, run_id, task_id, graph_version, node_type, status, payload_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(node_id) DO UPDATE SET
                 graph_version=excluded.graph_version,
                 status=excluded.status,
                 payload_json=excluded.payload_json,
                 updated_at=excluded.updated_at""",
            (node_id, run_id, task_id, graph_version, node_type, status, canonical_json(payload), now, now),
            commit=True,
        )

    def persist_edge(self, run_id: str, task_id: str, graph_version: int, edge_id: str, src: str, dst: str, edge_type: str, payload: dict[str, Any] | None = None) -> None:
        self._safe_execute(
            """INSERT INTO edges (edge_id, run_id, task_id, graph_version, src_node_id, dst_node_id, edge_type, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(edge_id) DO UPDATE SET
                 graph_version=excluded.graph_version,
                 payload_json=excluded.payload_json""",
            (edge_id, run_id, task_id, graph_version, src, dst, edge_type, canonical_json(payload or {}), utc_ms()),
            commit=True,
        )

    def persist_artifact(self, artifact_id: str, run_id: str, task_id: str, artifact_type: str, path: Path, metadata: dict[str, Any] | None = None) -> None:
        self._safe_execute(
            "INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (artifact_id, run_id, task_id, artifact_type, str(path), sha256_file(path), canonical_json(metadata or {}), utc_ms()),
            commit=True,
        )

    def persist_snapshot(self, snapshot_id: str, run_id: str, task_id: str, graph_version: int, path: Path) -> None:
        self._safe_execute(
            "INSERT INTO snapshots VALUES (?, ?, ?, ?, ?, ?, ?)",
            (snapshot_id, run_id, task_id, graph_version, str(path), sha256_file(path), utc_ms()),
            commit=True,
        )

    def validate_run_completeness(self, run_id: str) -> dict[str, Any]:
        """Check whether a run has all required events for a complete trace.

        Returns a dict with:
        - ``missing_events``: event types that should be present but are not.
        - ``event_counts``: mapping of event_type to its occurrence count.
        - ``is_complete``: ``True`` when no required events are missing.
        """
        events = self.list_events(run_id)
        event_counts: dict[str, int] = {}
        for e in events:
            event_counts[e.event_type] = event_counts.get(e.event_type, 0) + 1

        required = {"TaskStarted", "RepoPrepared", "GraphInitialized", "FinalReportGenerated"}
        # A run must end with either TaskSucceeded or TaskFailed (not both required).
        has_terminal = "TaskSucceeded" in event_counts or "TaskFailed" in event_counts
        missing = required - set(event_counts.keys())
        if not has_terminal:
            missing = missing | {"TaskSucceeded"}

        return {
            "missing_events": sorted(missing),
            "event_counts": dict(sorted(event_counts.items())),
            "is_complete": len(missing) == 0,
        }

    def rebuild_from_events(self, run_id: str) -> None:
        """Reconstruct all derived tables (nodes, edges) from the event stream.

        The events table is the immutable source of truth.  This method wipes
        the derived tables for *run_id* and replays every relevant event to
        rebuild them, which is useful for verification or after corruption.
        """
        from bagel.graph.fig_store import FIGStore
        from bagel.schemas.action import ActionProposal
        from bagel.schemas.belief import BeliefCommit
        from bagel.schemas.feedback import FeedbackNode
        from bagel.schemas.probe import ProbeProposal

        # Wipe derived data for this run.
        for table in ("nodes", "edges"):
            self._safe_execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
        self.conn.commit()

        fig = FIGStore()
        events = self.list_events(run_id)

        for event in events:
            payload = event.payload
            etype = event.event_type

            if etype == "BeliefCommitted":
                belief = BeliefCommit.model_validate(payload)
                fig.add_belief(belief)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    belief.belief_id, "belief", belief.lifecycle_state,
                    belief.model_dump(mode="json"),
                )
                for dep in belief.dependencies:
                    edge_id = f"dep_{belief.belief_id}_{dep}"
                    self.persist_edge(
                        run_id, event.task_id, event.graph_version,
                        edge_id, dep, belief.belief_id, "depends_on",
                    )

            elif etype in {"BeliefRevised", "BeliefStaled", "BeliefStaledByStructureConstraint", "BeliefRetired"} and payload.get("belief"):
                belief = BeliefCommit.model_validate(payload["belief"])
                fig.update_belief(belief)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    belief.belief_id, "belief", belief.lifecycle_state,
                    belief.model_dump(mode="json"),
                )

            elif etype == "BeliefSurvived" and payload.get("belief"):
                belief = BeliefCommit.model_validate(payload["belief"])
                fig.update_belief(belief)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    belief.belief_id, "belief", belief.lifecycle_state,
                    belief.model_dump(mode="json"),
                )

            elif etype in {"ActionProposed", "ActionRegenerated"}:
                action = ActionProposal.model_validate(payload)
                fig.add_action(action)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    action.action_id, "action", action.status,
                    action.model_dump(mode="json"),
                )
                for belief_id in action.supported_by_beliefs:
                    edge_id = f"sup_{action.action_id}_{belief_id}"
                    self.persist_edge(
                        run_id, event.task_id, event.graph_version,
                        edge_id, belief_id, action.action_id, "supports",
                    )

            elif etype == "ProbeProposed":
                probe = ProbeProposal.model_validate(payload)
                fig.add_probe(probe)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    probe.probe_id, "probe", "proposed",
                    probe.model_dump(mode="json"),
                )
                for belief_id in probe.target_beliefs:
                    edge_id = f"fal_{probe.probe_id}_{belief_id}"
                    self.persist_edge(
                        run_id, event.task_id, event.graph_version,
                        edge_id, probe.probe_id, belief_id, "falsifies",
                    )

            elif etype == "FeedbackReceived":
                feedback = FeedbackNode.model_validate(payload)
                fig.add_feedback(feedback)
                self.persist_node(
                    run_id, event.task_id, event.graph_version,
                    feedback.feedback_id, "feedback", feedback.result,
                    feedback.model_dump(mode="json"),
                )
                for action_id in feedback.related_actions:
                    edge_id = f"obs_{feedback.feedback_id}_{action_id}"
                    self.persist_edge(
                        run_id, event.task_id, event.graph_version,
                        edge_id, action_id, feedback.feedback_id, "observed",
                    )

    def _row_to_event(self, row: sqlite3.Row) -> EventRecord:
        return EventRecord(
            event_id=row["event_id"],
            run_id=row["run_id"],
            task_id=row["task_id"],
            graph_version=row["graph_version"],
            event_type=row["event_type"],
            payload=json.loads(row["payload_json"]),
            created_at=row["created_at"],
            actor=row["actor"],
            model_id=row["model_id"],
            prompt_hash=row["prompt_hash"],
            output_hash=row["output_hash"],
        )


def replay_event_types(events: Iterable[EventRecord]) -> list[str]:
    return [event.event_type for event in events]
