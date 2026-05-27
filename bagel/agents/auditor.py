from __future__ import annotations

from bagel.graph.shadow_projector import ShadowFingerprintGraph
from bagel.schemas.evidence import EvidenceCell
from bagel.schemas.probe import ProbeProposal


class PrimaryAuditor:
    auditor_id = "primary_auditor"

    def audit(self, shadow: ShadowFingerprintGraph) -> dict:
        omitted = [
            item for item in shadow.necessity_candidates
            if item.get("anchor_location") or item.get("anchor")
        ]
        candidates = [
            belief.belief_id for belief in shadow.beliefs
            if belief.lifecycle_state not in {"retired", "stale"}
        ]
        probes: list[ProbeProposal] = []
        cells: list[EvidenceCell] = []
        for belief in shadow.beliefs[:1]:
            belief_id = belief.belief_id
            signal_id = shadow.feedback[-1].feedback_id if shadow.feedback else "audit_signal"
            cells.append(
                EvidenceCell(
                    belief_id=belief_id,
                    signal_id=signal_id,
                    value=1,
                    weight=0.5,
                    rationale="Primary audit marks the candidate as circumstantial until executable probe confirms it. evidence_type=circumstantial",
                    auditor_id=self.auditor_id,
                    signal_role="tie_breaker",
                )
            )
            probes.append(
                ProbeProposal(
                    target_beliefs=[belief_id],
                    target_invariant="target implementation invariant",
                    mutation_operator="inject_singleton_dimension",
                    expected_discrimination="Challenge whether the target belief explains the executable failure.",
                    probe_type="unit_test",
                    expected_outcomes={"pass": "belief survives", "fail": "belief contradicted"},
                    target_symbol=belief.identity.get("target_object") if isinstance(belief.identity, dict) else None,
                )
            )
        return {
            "auditor_id": self.auditor_id,
            "candidate_faulty_beliefs": candidates,
            "omitted_belief_candidates": omitted,
            "alternative_explanations": [],
            "evidence_cells": [cell.model_dump(mode="json") for cell in cells],
            "proposed_probes": [p.model_dump(mode="json") for p in probes],
        }
