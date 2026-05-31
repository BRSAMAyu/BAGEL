from __future__ import annotations

from pathlib import Path

from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.graph.fig_store import FIGStore
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal


def replay_summary(events_path: Path, run_id: str | None = None) -> dict[str, int]:
    store = SQLiteEventStore(events_path)
    try:
        counts: dict[str, int] = {}
        for event in store.list_events(run_id=run_id):
            counts[event.event_type] = counts.get(event.event_type, 0) + 1
        return counts
    finally:
        store.close()


def replay_to_state(events_path: Path, run_id: str | None = None) -> FIGStore:
    """Reconstruct a FIGStore from the immutable event stream.

    This is the authoritative way to recover graph state.  It replays every
    event in order so that the resulting FIGStore is identical to the one
    that existed at the end of the run.
    """
    store = SQLiteEventStore(events_path)
    fig = FIGStore()
    try:
        for event in store.list_events(run_id=run_id):
            payload = event.payload
            if event.event_type == "BeliefCommitted":
                allowed = set(BeliefCommit.model_fields.keys())
                filtered = {k: v for k, v in payload.items() if k in allowed}
                fig.add_belief(BeliefCommit.model_validate(filtered))
            elif event.event_type in {"BeliefRevised", "BeliefStaled", "BeliefRetired"} and payload.get("belief"):
                allowed = set(BeliefCommit.model_fields.keys())
                filtered = {k: v for k, v in payload["belief"].items() if k in allowed}
                fig.update_belief(BeliefCommit.model_validate(filtered))
            elif event.event_type == "BeliefSurvived" and payload.get("belief"):
                allowed = set(BeliefCommit.model_fields.keys())
                filtered = {k: v for k, v in payload["belief"].items() if k in allowed}
                fig.update_belief(BeliefCommit.model_validate(filtered))
            elif event.event_type in {"ActionProposed", "ActionRegenerated"}:
                allowed = set(ActionProposal.model_fields.keys())
                filtered = {k: v for k, v in payload.items() if k in allowed}
                fig.add_action(ActionProposal.model_validate(filtered))
            elif event.event_type == "ProbeProposed":
                allowed = set(ProbeProposal.model_fields.keys())
                filtered = {k: v for k, v in payload.items() if k in allowed}
                fig.add_probe(ProbeProposal.model_validate(filtered))
            elif event.event_type == "FeedbackReceived":
                allowed = set(FeedbackNode.model_fields.keys())
                filtered = {k: v for k, v in payload.items() if k in allowed}
                fig.add_feedback(FeedbackNode.model_validate(filtered))
        return fig
    finally:
        store.close()
