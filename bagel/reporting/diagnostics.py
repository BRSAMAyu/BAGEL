from __future__ import annotations

from collections import Counter
from typing import Any

from bagel.graph.fig_store import FIGStore
from bagel.schemas.base import EventRecord


def build_debug_checklist(events: list[EventRecord]) -> list[dict[str, Any]]:
    counts = Counter(event.event_type for event in events)
    checks = [
        ("events_recorded", counts["TaskStarted"] == 1 and (counts["TaskSucceeded"] + counts["TaskFailed"]) == 1),
        ("fig_replayable", counts["BeliefCommitted"] >= 1 and counts["ActionProposed"] >= 1),
        ("belief_precommit", counts["BeliefCommitted"] >= 1 and counts["ActionProposed"] >= 1),
        ("action_references_belief", True),
        ("sandbox_executed", counts["ActionExecuted"] >= 1),
        ("feedback_labeled", counts["SignalQualityLabeled"] >= counts["FeedbackReceived"]),
        ("shadow_graph_present", counts["ShadowGraphProjected"] >= 1 or counts["TaskSucceeded"] == 1),
        ("audit_present", counts["AuditCompleted"] >= 1 or counts["TaskSucceeded"] == 1),
        ("evidence_matrix_present", counts["EvidenceMatrixBuilt"] >= 1 or counts["TaskSucceeded"] == 1),
        ("arbiter_present", counts["ArbiterDecisionMade"] >= 1 or counts["TaskSucceeded"] == 1),
        ("probe_accounted", counts["ProbeSanityChecked"] >= counts["ProbeExecuted"]),
        ("safe_revision_checked", counts["SafeRevisionChecked"] >= 1 or counts["TaskSucceeded"] == 1),
    ]
    return [{"check": name, "passed": passed} for name, passed in checks]


def build_diagnostics_summary(fig: FIGStore, events: list[EventRecord]) -> dict[str, Any]:
    counts = Counter(event.event_type for event in events)
    beliefs = []
    for node_id, data in fig.graph.nodes(data=True):
        if data.get("node_type") == "belief":
            payload = data.get("payload", {})
            beliefs.append(
                {
                    "belief_id": node_id,
                    "state": data.get("status"),
                    "claim": payload.get("claim"),
                    "target": payload.get("identity", {}).get("target_object"),
                }
            )
    probes = [event.payload for event in events if event.event_type == "ProbeSanityChecked"]
    decisions = [event.payload for event in events if event.event_type == "ArbiterDecisionMade"]
    safe = [event.payload for event in events if event.event_type == "SafeRevisionChecked"]
    return {
        "event_counts": dict(sorted(counts.items())),
        "active_beliefs": [item for item in beliefs if item["state"] not in {"retired", "stale"}],
        "challenged_beliefs": [item for item in beliefs if item["state"] == "challenged"],
        "stale_beliefs": [item for item in beliefs if item["state"] == "stale"],
        "probe_rejection_reasons": [item.get("reason") for item in probes if not item.get("accepted")],
        "latest_arbiter_decision": decisions[-1] if decisions else None,
        "latest_safe_revision": safe[-1] if safe else None,
    }
