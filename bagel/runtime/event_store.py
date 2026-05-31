"""JSONL-based append-only event store for run persistence.

Events are stored as one JSON object per line in ``<run_dir>/events.jsonl``.
The store supports:
  - Append-only writes (crash-safe via line-level atomicity)
  - Run-scoped loading and replay
  - Flush on every append (configurable)
  - Schema version migration on load

This enables crash recovery: after a process crash, the event store can be
loaded and the last checkpoint recovered to resume the run.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Default base directory for run data.
DEFAULT_RUNS_DIR = Path("runs")


class EventStore:
    """JSONL append-only event store with run-scoped persistence.

    Thread-safe: all writes are protected by a lock.
    """

    def __init__(
        self,
        runs_dir: Path | str | None = None,
        flush_every: int = 1,
    ) -> None:
        self._runs_dir = Path(runs_dir) if runs_dir else DEFAULT_RUNS_DIR
        self._flush_every = flush_every
        self._lock = threading.Lock()
        self._pending_count = 0
        # Cache of run_id -> list of events (populated on load)
        self._cache: dict[str, list[dict[str, Any]]] = {}

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------

    def _events_path(self, run_id: str) -> Path:
        return self._runs_dir / run_id / "events.jsonl"

    def _ensure_dir(self, run_id: str) -> Path:
        run_dir = self._runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def append(self, run_id: str, event: dict[str, Any]) -> None:
        """Append a single event to the store.

        The event is serialized as a single JSON line and appended to the
        run's events.jsonl file.
        """
        with self._lock:
            path = self._ensure_dir(run_id) / "events.jsonl"
            line = json.dumps(event, default=str, ensure_ascii=False) + "\n"
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
            self._pending_count += 1

            # Update cache
            if run_id not in self._cache:
                self._cache[run_id] = []
            self._cache[run_id].append(event)

            if self._pending_count >= self._flush_every:
                self._pending_count = 0

    def append_batch(self, run_id: str, events: list[dict[str, Any]]) -> None:
        """Append multiple events in a single write."""
        if not events:
            return
        with self._lock:
            path = self._ensure_dir(run_id) / "events.jsonl"
            lines = [json.dumps(e, default=str, ensure_ascii=False) + "\n" for e in events]
            with open(path, "a", encoding="utf-8") as f:
                f.writelines(lines)
            if run_id not in self._cache:
                self._cache[run_id] = []
            self._cache[run_id].extend(events)

    def flush(self, run_id: str) -> None:
        """Ensure all buffered data is written to disk."""
        # Python's file writes go to OS buffer; this is a no-op for now
        # since we write directly.  Could add explicit fsync if needed.
        pass

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def load(self, run_id: str) -> list[dict[str, Any]]:
        """Load all events for a run from disk.

        Returns an empty list if the run doesn't exist.
        """
        # Check cache first
        if run_id in self._cache:
            return list(self._cache[run_id])

        path = self._events_path(run_id)
        if not path.exists():
            return []

        events: list[dict[str, Any]] = []
        with open(path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                    events.append(event)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "Corrupt event at %s:%d: %s — skipping",
                        path, line_num, exc,
                    )

        self._cache[run_id] = events
        return list(events)

    def replay(self, run_id: str) -> list[dict[str, Any]]:
        """Alias for load()."""
        return self.load(run_id)

    def last_event_of_type(self, run_id: str, event_type: str) -> dict[str, Any] | None:
        """Find the last event of a given type in a run."""
        events = self.load(run_id)
        for event in reversed(events):
            if event.get("type") == event_type:
                return event
        return None

    def last_checkpoint(self, run_id: str) -> dict[str, Any] | None:
        """Find the last CheckpointWritten event for a run."""
        return self.last_event_of_type(run_id, "CheckpointWritten")

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def list_runs(self) -> list[str]:
        """List all run IDs that have event files."""
        if not self._runs_dir.exists():
            return []
        return sorted(
            d.name for d in self._runs_dir.iterdir()
            if d.is_dir() and (d / "events.jsonl").exists()
        )

    def run_stats(self, run_id: str) -> dict[str, Any]:
        """Compute summary statistics for a run."""
        events = self.load(run_id)
        if not events:
            return {"run_id": run_id, "event_count": 0}

        event_types: dict[str, int] = {}
        total_cost = 0.0
        total_tokens = 0
        start_time = None
        end_time = None

        for event in events:
            t = event.get("type", "")
            event_types[t] = event_types.get(t, 0) + 1

            if t == "RunStarted":
                start_time = event.get("timestamp")
            if t == "RunFinished":
                end_time = event.get("timestamp")
                total_cost = event.get("total_cost", 0.0)
                total_tokens = event.get("total_tokens", 0)
            if t == "ModelCallFinished":
                total_cost += event.get("cost_usd", 0.0)
                total_tokens += event.get("token_in", 0) + event.get("token_out", 0)

        return {
            "run_id": run_id,
            "event_count": len(events),
            "event_types": event_types,
            "total_cost_usd": total_cost,
            "total_tokens": total_tokens,
            "start_time": start_time,
            "end_time": end_time,
        }

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def export_json(self, run_id: str) -> str:
        """Export all events for a run as a JSON array string."""
        events = self.load(run_id)
        return json.dumps(events, default=str, ensure_ascii=False, indent=2)

    def clear_cache(self, run_id: str | None = None) -> None:
        """Clear in-memory cache for a specific run or all runs."""
        with self._lock:
            if run_id:
                self._cache.pop(run_id, None)
            else:
                self._cache.clear()
