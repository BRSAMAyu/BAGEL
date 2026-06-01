from __future__ import annotations

import math
import re
from typing import Any

from bagel.arbiter.bnf import check_bnf_compliance
from bagel.graph.shadow_projector import ShadowFingerprintGraph
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix
from bagel.schemas.feedback import FeedbackNode


QUALITY_WEIGHT = {
    "valid_signal": 1.0,
    "noisy_signal": 0.2,
    "flaky_signal": 0.2,
    "environment_error": 0.0,
    "insufficient_signal": 0.0,
    "timeout": 0.0,
    "timeout_sut": 0.7,
    "timeout_infra": 0.0,
}

CORE_EVIDENCE_TYPES = {"direct_contradiction", "probe_direct_contradiction"}


class EvidenceMatrixBuilder:
    def compute_empirical_entropy(self, matrix: EvidenceMatrix) -> float:
        """Compute attribution entropy from raw evidence distribution, NOT from asymmetric activation scores.

        This prevents entropy collapse when a single strong contradiction dominates.
        Uses the distribution of +1 cells across beliefs as a proxy for attribution uncertainty.
        """
        import math

        # Count how many contradiction signals each belief has
        belief_contradiction_count: dict[str, int] = {}
        for cell in matrix.cells:
            if cell.value == 1 and cell.signal_role in ("core_contradiction", "tie_breaker"):
                belief_contradiction_count.setdefault(cell.belief_id, 0)
                belief_contradiction_count[cell.belief_id] += 1

        if not belief_contradiction_count:
            return 0.0

        total = sum(belief_contradiction_count.values())
        if total == 0:
            return 0.0

        probs = [count / total for count in belief_contradiction_count.values()]
        entropy = -sum(p * math.log(p) for p in probs if p > 0)
        return entropy

    def merge_multi_auditor_cells(
        self,
        primary_cells: list[EvidenceCell],
        adversarial_cells: list[EvidenceCell],
        credibility_weights: dict[str, float],
    ) -> list[EvidenceCell]:
        """Merge cells from multiple auditors with credibility weighting.

        Each cell's weight is scaled by the credibility weight of its auditor.
        Cells with zero credibility are dropped.  When the same (belief_id,
        signal_id) pair appears from multiple auditors, the cell with the
        higher credibility-adjusted weight wins; ties go to the adversarial
        auditor so that the system errs on the side of caution.
        """
        weighted: list[EvidenceCell] = []
        for cell in primary_cells + adversarial_cells:
            weight = credibility_weights.get(cell.auditor_id or "", 1.0)
            if weight <= 0.0:
                continue
            adjusted = cell.model_copy(update={"weight": cell.weight * weight})
            weighted.append(adjusted)

        # Deduplicate: keep highest-weight cell per (belief_id, signal_id).
        best: dict[tuple[str, str], EvidenceCell] = {}
        for cell in weighted:
            key = (cell.belief_id, cell.signal_id)
            if key not in best or cell.weight >= best[key].weight:
                best[key] = cell

        return list(best.values())

    def build(self, shadow: ShadowFingerprintGraph, feedback: FeedbackNode, auditor_id: str = "primary_auditor") -> EvidenceMatrix:
        candidate_ids = [
            belief.belief_id for belief in shadow.beliefs
            if belief.lifecycle_state not in {"retired", "stale"}
            and check_bnf_compliance(belief).compliant
        ]
        related_belief_ids = _beliefs_related_to_feedback(shadow, feedback)
        weight = signal_weight(feedback)
        ignored = [feedback.feedback_id] if weight == 0.0 else []
        cells: list[EvidenceCell] = []
        if not ignored:
            for belief in shadow.beliefs:
                belief_id = belief.belief_id
                if belief_id not in candidate_ids:
                    continue
                value, role, subtype, relevance, anchor, cascade, rationale = self._classify(
                    belief,
                    feedback,
                    related_to_belief=belief_id in related_belief_ids,
                )
                cells.append(
                    EvidenceCell(
                        belief_id=belief_id,
                        signal_id=feedback.feedback_id,
                        value=value,
                        weight=weight,
                        rationale=rationale,
                        auditor_id=auditor_id,
                        signal_role=role,
                        evidence_subtype=subtype,
                        relevance=relevance,
                        anchor=anchor,
                        cascade_suspected=cascade,
                    )
                )
        return EvidenceMatrix(candidate_beliefs=candidate_ids, signals=[feedback.feedback_id], cells=cells, ignored_signals=ignored)

    def update_with_probe_results(self, matrix: EvidenceMatrix, probe_feedback: list[FeedbackNode]) -> EvidenceMatrix:
        cells = list(matrix.cells)
        signals = list(matrix.signals)
        ignored = list(matrix.ignored_signals)
        for feedback in probe_feedback:
            signals.append(feedback.feedback_id)
            weight = signal_weight(feedback)
            if weight == 0:
                ignored.append(feedback.feedback_id)
                continue
            for belief_id in matrix.candidate_beliefs:
                if feedback.result == "failed":
                    value = 1
                    role = "core_contradiction"
                    subtype = "claim_falsifying"
                    rationale = "Probe failed, so the targeted invariant remains contradicted."
                elif feedback.result == "passed":
                    value = -1
                    role = "survival"
                    subtype = "survival_supporting"
                    rationale = "Probe passed, so the targeted invariant survived this falsification attempt."
                else:
                    value = 0
                    role = "noise"
                    subtype = "relevance_only"
                    rationale = "Probe did not produce a discriminative signal."
                evidence_type = "probe_direct_contradiction" if role == "core_contradiction" else role
                cells.append(
                    EvidenceCell(
                        belief_id=belief_id,
                        signal_id=feedback.feedback_id,
                        value=value,
                        weight=weight,
                        rationale=f"{rationale} evidence_type={evidence_type}",
                        auditor_id="probe_engine",
                        signal_role=role,
                        evidence_subtype=subtype,
                        relevance=1.0 if value else 0.2,
                        anchor=feedback.raw_output_ref or feedback.feedback_id,
                    )
                )
        return matrix.model_copy(update={"signals": signals, "cells": cells, "ignored_signals": ignored})

    def merge_auditor_cells(self, matrix: EvidenceMatrix, auditor_payload: Any) -> EvidenceMatrix:
        cells = list(matrix.cells)
        signals = list(matrix.signals)
        if hasattr(auditor_payload, "model_dump"):
            auditor_payload = auditor_payload.model_dump(mode="json")
        if not isinstance(auditor_payload, dict):
            return matrix
        raw_cells = auditor_payload.get("evidence_cells")
        if raw_cells is None:
            raw_cells = auditor_payload.get("competing_cells", [])
        for raw_cell in raw_cells:
            cell = EvidenceCell.model_validate(raw_cell)
            cells.append(cell)
            if cell.signal_id not in signals:
                signals.append(cell.signal_id)
        return matrix.model_copy(update={"signals": signals, "cells": cells})

    def _classify(self, belief: Any, feedback: FeedbackNode, *, related_to_belief: bool = False) -> tuple[int, str, str, float, str | None, bool, str]:
        claim = str(_belief_field(belief, "claim", "")).lower()
        identity = _belief_field(belief, "identity", {})
        target = str(identity.get("target_object", "") if isinstance(identity, dict) else "").lower()
        causal_role = str(identity.get("causal_role", "") if isinstance(identity, dict) else "").lower()
        fingerprint = str(identity.get("supported_action_fingerprint", "") if isinstance(identity, dict) else "").lower()
        belief_type = str(_belief_field(belief, "belief_type", "")).lower()
        confidence = str(_belief_field(belief, "confidence_textual", "")).lower()
        summary = feedback.observed_summary.lower()
        tokens = _tokens(claim + " " + target)
        matched = {token for token in tokens if token and token in summary}
        target_matched = _target_matches_feedback(target, feedback)
        relevance = _relevance(len(matched), len(tokens), related_to_belief)
        if target_matched:
            relevance = max(relevance, 0.65)
        related = related_to_belief or target_matched or relevance >= 0.45
        anchor = feedback.raw_output_ref or feedback.feedback_id
        cascade = _looks_cascaded(summary, feedback)
        action_precommit = (
            belief_type == "patch_strategy"
            or causal_role == "action_precommit"
            or fingerprint.startswith(("edit:", "shell_command:", "code_edit:"))
        )
        collection_precommit = (
            belief_type == "test_intent"
            or causal_role in {"feedback_collection", "evidence_collection"}
            or fingerprint.startswith(("test:", "inspect:"))
        )
        harness_precommit = confidence == "harness_action_precommit" or action_precommit or collection_precommit
        if feedback.result == "failed":
            if related_to_belief and action_precommit:
                return 1, "core_contradiction", "claim_falsifying", max(relevance, 0.9), anchor, False, "Failing executable feedback falsifies the related action precommit."
            if related_to_belief and collection_precommit and feedback.signal_quality == "valid_signal":
                return -1, "survival", "survival_supporting", max(relevance, 0.7), anchor, False, "The related collection action produced a valid discriminative feedback signal."
            if _implementation_failure(summary):
                return 1, "irrelevant", "implementation_ambiguous", min(relevance, 0.4), anchor, True, "Failing feedback is patch/application ambiguous, so it cannot hard-falsify the claim."
            if related or not target:
                target_only_anchor = target_matched and not related_to_belief and not harness_precommit and relevance < 0.8
                subtype = "action_effect_falsifying" if target_only_anchor or ((related_to_belief or harness_precommit) and len(matched) <= 1) else "claim_falsifying"
                role = "core_contradiction" if subtype == "claim_falsifying" and not cascade else "tie_breaker"
                return 1, role, subtype, max(relevance, 0.7), anchor, cascade, "Failing executable feedback contradicts a claim/action effect with structural anchor."
            return 0, "irrelevant", "relevance_only", relevance, anchor, cascade, "Failing feedback does not directly target this belief."
        if feedback.result == "passed":
            if related_to_belief and (action_precommit or collection_precommit):
                return -1, "survival", "survival_supporting", max(relevance, 0.8), anchor, False, "Related action precommit survived executable feedback."
            if related:
                return -1, "survival", "survival_supporting", max(relevance, 0.7), anchor, False, "Directly related executable feedback passed."
            return 0, "irrelevant", "relevance_only", relevance, anchor, False, "Unrelated passing feedback is not treated as survival evidence."
        return 0, "noise", "relevance_only", relevance, anchor, False, "Feedback is not a valid discriminative signal."


def _tokens(text: str) -> set[str]:
    stop = {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "bug",
        "likely",
        "failure",
        "test",
        "will",
        "provide",
        "evidence",
        "relevant",
        "next",
        "repair",
        "decision",
        "pending",
        "workspace",
        "action",
        "targeting",
        "expected",
        "improve",
        "validate",
        "candidate",
        "executing",
        "validation",
        "command",
        "produce",
        "valid",
        "feedback",
        "signal",
        "task",
        "inspecting",
        "swe",
        "bench",
    }
    return {token for token in re.findall(r"[a-z0-9_]+", text.lower()) if len(token) >= 3 and token not in stop}


def signal_weight(feedback: FeedbackNode) -> float:
    return QUALITY_WEIGHT.get(feedback.signal_quality, 0.0) * max(0.0, 1.0 - feedback.volatility_index)


def _relevance(matched: int, total: int, related_action: bool) -> float:
    base = 0.35 if related_action else 0.0
    if total <= 0:
        return 0.7 if related_action else 0.0
    return min(1.0, base + matched / max(1, min(total, 6)))


def _beliefs_related_to_feedback(shadow: ShadowFingerprintGraph, feedback: FeedbackNode) -> set[str]:
    related_actions = set(feedback.related_actions or [])
    for edge in shadow.edges:
        if edge.edge_type == "observed" and edge.dst == feedback.feedback_id:
            related_actions.add(edge.src)
    if not related_actions:
        return set()
    return {
        edge.src
        for edge in shadow.edges
        if edge.edge_type == "supports" and edge.dst in related_actions
    }


def _belief_field(belief: Any, field: str, default: Any = None) -> Any:
    if hasattr(belief, field):
        return getattr(belief, field)
    if isinstance(belief, dict):
        return belief.get(field, default)
    return default


def _target_matches_feedback(target: str, feedback: FeedbackNode) -> bool:
    if not target:
        return False
    haystack = " ".join(
        [
            feedback.observed_summary.lower(),
            " ".join(item.lower() for item in feedback.touched_files),
            " ".join(item.lower() for item in feedback.failure_units),
        ]
    )
    if target in haystack:
        return True
    target_tokens = _tokens(target)
    if not target_tokens:
        return False
    return bool(target_tokens & _tokens(haystack))


def _looks_cascaded(summary: str, feedback: FeedbackNode) -> bool:
    if len(feedback.failure_units) >= 4:
        roots = {unit.split("::", 1)[0] for unit in feedback.failure_units}
        if len(roots) == 1:
            return True
    cascade_terms = ("downstream", "teardown", "collection", "many failures", "cascading")
    return any(term in summary for term in cascade_terms)


def _implementation_failure(summary: str) -> bool:
    terms = ("patch failed", "hunk failed", "syntaxerror", "indentationerror", "importerror")
    return any(term in summary for term in terms)
