"""Adversarial Auditor for BAGEL heterogeneous audit.

Role: Assume the Primary Auditor's attribution is wrong, design the minimal probe
that could overturn it.

The adversarial auditor does NOT give opinions or produce natural language debate.
It produces: alternative_faulty_beliefs, competing_evidence_cells,
minimal_discrimination_probes. Every claim is anchored to trace/AST/dataflow.

This is the rule-based (deterministic) implementation. It uses graph topology,
dependency analysis, and belief metadata to find alternative attributions without
requiring an LLM. A model gateway can be provided for optional semantic analysis,
but the core logic is fully deterministic.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from bagel.graph.shadow_projector import ShadowFingerprintGraph
from bagel.schemas.evidence import EvidenceCell
from bagel.schemas.probe import ProbeProposal


class AdversarialAuditorResult(BaseModel):
    """Structured output from the adversarial audit pass."""

    auditor_id: str = "adversarial_auditor"
    challenged_belief_ids: list[str] = []
    alternative_attribution: list[str] = []
    competing_cells: list[EvidenceCell] = []
    proposed_tiebreaker_probes: list[ProbeProposal] = []
    rationale: str = ""


# ---------------------------------------------------------------------------
# Internal helper data structures
# ---------------------------------------------------------------------------

class _BeliefView:
    """Lightweight accessor over belief data from ShadowFingerprintGraph.

    Accepts either a ShadowBelief model (new) or a raw dict (legacy).
    """

    __slots__ = ("raw",)

    def __init__(self, raw: Any) -> None:
        # Normalize ShadowBelief models to dicts
        if hasattr(raw, "model_dump"):
            self.raw = raw.model_dump(mode="json")
        elif isinstance(raw, dict):
            self.raw = raw
        else:
            self.raw = {}

    @property
    def belief_id(self) -> str:
        return self.raw.get("belief_id", "")

    @property
    def claim(self) -> str:
        return self.raw.get("claim", "")

    @property
    def target_object(self) -> str:
        return self.raw.get("identity", {}).get("target_object", "")

    @property
    def causal_role(self) -> str:
        return self.raw.get("identity", {}).get("causal_role", "")

    @property
    def responsibility(self) -> str:
        return self.raw.get("responsibility", "explicit_driver")

    @property
    def lifecycle_state(self) -> str:
        return self.raw.get("lifecycle_state", "nominal")

    @property
    def belief_type(self) -> str:
        return self.raw.get("belief_type", "other")

    @property
    def dependencies(self) -> list[str]:
        return self.raw.get("dependencies", [])

    @property
    def supported_actions(self) -> list[str]:
        return self.raw.get("supported_actions", [])

    @property
    def falsification_condition(self) -> str:
        return self.raw.get("falsification_condition", "")

    @property
    def fingerprint_source(self) -> str:
        return self.raw.get("identity", {}).get("fingerprint_source", "intent")

    @property
    def risk_level(self) -> str:
        return self.raw.get("risk_level", "medium")


class AdversarialAuditor:
    """Challenges Primary Auditor attributions by designing minimal discrimination probes.

    The adversarial auditor does NOT give opinions.  It designs executable
    experiments that could overturn the primary attribution.  If it cannot
    find a discriminating probe, it defers to the primary auditor.

    Deterministic / rule-based strategy
    ------------------------------------
    1. For each primary candidate faulty belief, find beliefs that are
       *transitive dependencies* -- if the root dependency is wrong, the
       primary candidate inherits the blame.
    2. Find beliefs with *different causal roles* that touch the same
       target object (e.g. an ``api_contract`` vs a ``shape_invariant``).
    3. Find beliefs with different *responsibility* levels that overlap
       on supported actions.
    4. Find beliefs whose ``fingerprint_source`` is weaker (``intent`` vs
       ``ast``/``dataflow``) as attribution is less grounded.
    5. For each alternative, design a minimal probe that would produce
       different outcomes depending on which belief is actually faulty.
    """

    auditor_id = "adversarial_auditor"

    def __init__(self, model_gateway=None, config=None) -> None:
        self.gateway = model_gateway
        self.config = config

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def challenge_attribution(
        self,
        shadow_graph: ShadowFingerprintGraph,
        primary_candidate_faulty: list[str],
        primary_evidence_cells: list[EvidenceCell],
        feedback: Any,  # FeedbackNode
        graph: Any,  # FIGStore for reference (may be None)
    ) -> AdversarialAuditorResult:
        """Challenge the primary auditor's attribution.

        Strategy:
        1. For each primary candidate faulty belief, find what would need to be
           true for the primary attribution to be WRONG.
        2. For beliefs NOT flagged as faulty by primary, check if they should be.
        3. Design minimal probes that discriminate between primary and
           alternative hypotheses.
        """
        belief_views = self._build_belief_index(shadow_graph)
        if not belief_views:
            return AdversarialAuditorResult(rationale="No beliefs in shadow graph to challenge.")

        primary_set = set(primary_candidate_faulty)

        # Step 1: find alternative faulty candidates
        alternative_ids = self._find_alternative_candidates(
            belief_views, primary_set, shadow_graph, graph,
        )

        if not alternative_ids:
            return AdversarialAuditorResult(
                challenged_belief_ids=list(primary_set),
                rationale="No viable alternative attributions found; deferring to primary auditor.",
            )

        # Step 2: build competing evidence cells for alternatives
        competing_cells = self._generate_competing_cells(
            alternative_ids, belief_views, shadow_graph, feedback,
        )

        # Step 3: design discrimination probes
        probes: list[ProbeProposal] = []
        for alt_id in alternative_ids:
            # Find a primary candidate to pair this alternative against
            paired_primary = self._best_primary_pair(
                alt_id, primary_set, belief_views,
            )
            probe = self._design_discrimination_probe(
                paired_primary, alt_id, belief_views, shadow_graph, graph,
            )
            if probe is not None:
                probes.append(probe)

        # Cap probes to a reasonable number
        max_probes = self._max_tiebreaker_probes()
        probes = probes[:max_probes]

        # Build rationale from the analysis
        rationale = self._build_rationale(
            primary_set, alternative_ids, belief_views, probes,
        )

        return AdversarialAuditorResult(
            challenged_belief_ids=list(primary_set),
            alternative_attribution=list(alternative_ids),
            competing_cells=competing_cells,
            proposed_tiebreaker_probes=probes,
            rationale=rationale,
        )

    # ------------------------------------------------------------------
    # Legacy compatibility -- the old .audit() signature still works
    # ------------------------------------------------------------------

    def audit(self, shadow: ShadowFingerprintGraph, matrix: Any = None) -> dict:
        """Legacy entry-point kept for backward compatibility.

        New callers should use ``challenge_attribution`` instead.
        """
        primary_candidates = [
            b.belief_id if hasattr(b, "belief_id") else b.get("belief_id", "")
            for b in shadow.beliefs
            if (b.lifecycle_state if hasattr(b, "lifecycle_state") else b.get("lifecycle_state", "nominal"))
            not in {"retired", "stale"}
        ]
        result = self.challenge_attribution(
            shadow_graph=shadow,
            primary_candidate_faulty=primary_candidates,
            primary_evidence_cells=[],
            feedback=None,
            graph=None,
        )
        return {
            "auditor_id": self.auditor_id,
            "evidence_cells": [c.model_dump(mode="json") for c in result.competing_cells],
            "proposed_probes": [p.model_dump(mode="json") for p in result.proposed_tiebreaker_probes],
            "alternative_attribution": result.alternative_attribution,
            "rationale": result.rationale,
        }

    # ------------------------------------------------------------------
    # Core analysis helpers
    # ------------------------------------------------------------------

    def _build_belief_index(
        self, shadow: ShadowFingerprintGraph,
    ) -> dict[str, _BeliefView]:
        """Index all active (non-retired, non-stale) beliefs by id."""
        views: dict[str, _BeliefView] = {}
        for raw in shadow.beliefs:
            bv = _BeliefView(raw)
            if bv.lifecycle_state not in {"retired", "stale"}:
                views[bv.belief_id] = bv
        return views

    def _find_alternative_candidates(
        self,
        belief_views: dict[str, _BeliefView],
        primary_faulty: set[str],
        shadow: ShadowFingerprintGraph,
        graph: Any,
    ) -> list[str]:
        """Find beliefs NOT flagged by primary that could alternatively explain the failure.

        Heuristics (all deterministic):
        A. Transitive dependency: a belief that the primary candidate depends on.
        B. Same-target, different causal role: different belief type on same object.
        C. Assumed-context responsibility: a context belief that supports a faulty action.
        D. Weak fingerprint: beliefs whose fingerprint_source is 'intent' only.
        E. Shared supported actions: beliefs that support the same actions as primary
           candidates.
        """
        candidates: dict[str, float] = {}  # belief_id -> relevance score

        # Build adjacency from shadow edges
        dep_edges = self._extract_dependency_edges(shadow)
        support_edges = self._extract_support_edges(shadow)

        # -- Heuristic A: transitive dependencies of primary faulty beliefs --
        for primary_id in primary_faulty:
            for dep_id in self._transitive_deps(primary_id, dep_edges):
                if dep_id not in primary_faulty and dep_id in belief_views:
                    candidates[dep_id] = candidates.get(dep_id, 0.0) + 3.0

        # -- Heuristic B: same target_object, different causal_role / belief_type --
        primary_targets: dict[str, list[str]] = {}
        primary_roles: dict[str, str] = {}
        primary_types: dict[str, str] = {}
        for pid in primary_faulty:
            if pid in belief_views:
                bv = belief_views[pid]
                tgt = bv.target_object
                if tgt:
                    primary_targets.setdefault(tgt, []).append(pid)
                primary_roles[pid] = bv.causal_role
                primary_types[pid] = bv.belief_type

        for bid, bv in belief_views.items():
            if bid in primary_faulty:
                continue
            tgt = bv.target_object
            if tgt and tgt in primary_targets:
                # Different causal role or belief type on same target
                for pid in primary_targets[tgt]:
                    if bv.causal_role != primary_roles.get(pid, ""):
                        candidates[bid] = candidates.get(bid, 0.0) + 2.0
                    if bv.belief_type != primary_types.get(pid, ""):
                        candidates[bid] = candidates.get(bid, 0.0) + 1.5

        # -- Heuristic C: assumed_context beliefs that are transitive deps --
        for bid, bv in belief_views.items():
            if bid in primary_faulty:
                continue
            if bv.responsibility == "assumed_context":
                # Check if any primary faulty depends (transitively) on this
                for pid in primary_faulty:
                    if bid in self._transitive_deps(pid, dep_edges):
                        candidates[bid] = candidates.get(bid, 0.0) + 2.5

        # -- Heuristic D: weak fingerprint source --
        for bid, bv in belief_views.items():
            if bid in primary_faulty:
                continue
            if bid in candidates and bv.fingerprint_source == "intent":
                candidates[bid] = candidates.get(bid, 0.0) + 1.0

        # -- Heuristic E: shared supported actions with primary faulty --
        for bid, bv in belief_views.items():
            if bid in primary_faulty or not bv.supported_actions:
                continue
            for pid in primary_faulty:
                if pid in belief_views:
                    pv = belief_views[pid]
                    shared = set(bv.supported_actions) & set(pv.supported_actions)
                    if shared:
                        candidates[bid] = candidates.get(bid, 0.0) + 1.0 * len(shared)

        # Rank by relevance score descending
        ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)
        return [bid for bid, _ in ranked]

    def _design_discrimination_probe(
        self,
        belief_a_id: str,
        belief_b_id: str,
        belief_views: dict[str, _BeliefView],
        shadow: ShadowFingerprintGraph,
        graph: Any,
    ) -> Optional[ProbeProposal]:
        """Design a minimal probe that would produce different outcomes depending
        on whether belief_a (primary) or belief_b (alternative) is actually faulty.

        The key insight: if belief_a and belief_b have different falsification
        conditions or target different invariants, we can design a probe that
        targets the *difference* between them.
        """
        bva = belief_views.get(belief_a_id)
        bvb = belief_views.get(belief_b_id)
        if bva is None or bvb is None:
            return None

        # Determine what differs between the two beliefs
        target_invariant, mutation_op, expected_disc = self._probe_spec_from_diff(
            bva, bvb,
        )
        if target_invariant is None:
            return None

        # Choose probe type based on belief types
        probe_type = self._infer_probe_type(bva, bvb)

        # Determine target symbol -- prefer the alternative belief's target
        target_symbol = bvb.target_object or bva.target_object or None

        return ProbeProposal(
            target_beliefs=[belief_b_id, belief_a_id],
            target_invariant=target_invariant,
            mutation_operator=mutation_op,
            expected_discrimination=expected_disc,
            probe_type=probe_type,
            expected_outcomes={
                "pass": f"Belief {belief_b_id} survives -- alternative attribution weakened",
                "fail": f"Belief {belief_b_id} contradicted -- alternative attribution strengthened",
            },
            risk="low",
            target_symbol=target_symbol,
        )

    def _generate_competing_cells(
        self,
        alternative_beliefs: list[str],
        belief_views: dict[str, _BeliefView],
        shadow: ShadowFingerprintGraph,
        feedback: Any,
    ) -> list[EvidenceCell]:
        """Generate evidence cells for alternative attributions.

        Each cell records that the adversarial auditor considers this belief
        as a viable alternative, with rationale anchored to the specific
        reason (dependency, same-target, context-assumption, etc.).
        """
        cells: list[EvidenceCell] = []
        signal_id = "adversarial_review"
        if feedback is not None and hasattr(feedback, "feedback_id"):
            signal_id = feedback.feedback_id

        dep_edges = self._extract_dependency_edges(shadow)
        primary_set = {
            bv.belief_id for bv in belief_views.values()
            if bv.responsibility == "explicit_driver"
        }

        for alt_id in alternative_beliefs:
            bv = belief_views.get(alt_id)
            if bv is None:
                continue

            rationale_parts: list[str] = []

            # Anchor: why is this a viable alternative?
            if bv.responsibility == "assumed_context":
                rationale_parts.append(
                    f"Belief {alt_id} is an assumed_context dependency. "
                    f"If this assumption is wrong, the primary attribution cascades."
                )
            if bv.fingerprint_source == "intent":
                rationale_parts.append(
                    f"Belief {alt_id} has only intent-level fingerprinting (no AST/dataflow validation)."
                )

            # Check transitive dep relationship
            for pid in primary_set:
                if alt_id in self._transitive_deps(pid, dep_edges):
                    rationale_parts.append(
                        f"Belief {alt_id} is a transitive dependency of primary candidate {pid}."
                    )

            # Same target, different role
            for pid in primary_set:
                pv = belief_views.get(pid)
                if pv and pv.target_object == bv.target_object and pv.belief_type != bv.belief_type:
                    rationale_parts.append(
                        f"Belief {alt_id} targets '{bv.target_object}' with type "
                        f"'{bv.belief_type}' vs primary type '{pv.belief_type}'."
                    )

            rationale = (
                " ".join(f"Adversarial review: {part}" for part in rationale_parts)
                if rationale_parts
                else "Adversarial review: alternative attribution candidate."
            )
            # Prepend evidence_type tag for the arbiter
            rationale = f"{rationale} evidence_type=circumstantial"

            cells.append(
                EvidenceCell(
                    belief_id=alt_id,
                    signal_id=signal_id,
                    value=1,  # adversarial proposes this as possibly faulty
                    weight=0.3,  # lower weight than primary -- circumstantial
                    rationale=rationale,
                    auditor_id=self.auditor_id,
                    signal_role="tie_breaker",
                )
            )

        return cells

    # ------------------------------------------------------------------
    # Probe design helpers
    # ------------------------------------------------------------------

    def _probe_spec_from_diff(
        self,
        bva: _BeliefView,
        bvb: _BeliefView,
    ) -> tuple[Optional[str], str, str]:
        """Derive probe specification from the *difference* between two beliefs.

        Returns (target_invariant, mutation_operator, expected_discrimination).
        Returns (None, "", "") if no discriminating probe can be designed.
        """
        # Case 1: different belief types on same target
        if bva.target_object == bvb.target_object and bva.belief_type != bvb.belief_type:
            return (
                f"Distinguish {bva.belief_type} vs {bvb.belief_type} fault on {bva.target_object}",
                f"test_{bvb.belief_type}_invariant",
                f"If the failure is actually {bvb.belief_type} (not {bva.belief_type}), "
                f"probing the {bvb.belief_type} invariant on {bva.target_object} should fail.",
            )

        # Case 2: different target objects but shared dependency chain
        if bva.target_object != bvb.target_object:
            return (
                f"Scope test: does failure localize to {bva.target_object} or {bvb.target_object}?",
                "inject_scope_boundary",
                f"If the failure is caused by {bvb.target_object} rather than "
                f"{bva.target_object}, a scope probe isolating {bvb.target_object} "
                f"should reproduce the failure while isolating {bva.target_object} should not.",
            )

        # Case 3: same target, same type, different responsibility level
        if bva.responsibility != bvb.responsibility:
            return (
                f"Responsibility test: {bva.responsibility} vs {bvb.responsibility} on {bva.target_object}",
                "test_assumption_independence",
                f"Belief {bvb.belief_id} is classified as '{bvb.responsibility}'. "
                f"If this assumption is independently violated, the failure reproduces "
                f"even when the primary belief is corrected.",
            )

        # Case 4: different causal roles
        if bva.causal_role != bvb.causal_role:
            return (
                f"Causal role test: {bva.causal_role} vs {bvb.causal_role}",
                "swap_causal_role",
                f"Beliefs have different causal roles. Probing the specific role "
                f"'{bvb.causal_role}' should discriminate between them.",
            )

        # No discriminating dimension found
        return None, "", ""

    def _infer_probe_type(self, bva: _BeliefView, bvb: _BeliefView) -> str:
        """Infer the best probe type from belief metadata."""
        types = {bva.belief_type, bvb.belief_type}
        if "shape_invariant" in types or "dtype_invariant" in types:
            return "property_test"
        if "api_contract" in types:
            return "differential_test"
        if "dependency_assumption" in types:
            return "static_check"
        if "test_intent" in types:
            return "minimal_reproducer"
        return "unit_test"

    # ------------------------------------------------------------------
    # Graph topology helpers
    # ------------------------------------------------------------------

    def _extract_dependency_edges(
        self, shadow: ShadowFingerprintGraph,
    ) -> dict[str, list[str]]:
        """Build a dependency adjacency map from shadow graph edges.

        Returns {source -> [targets]} for edges of type 'depends_on'.
        """
        deps: dict[str, list[str]] = {}
        for edge in shadow.edges:
            edge_type = edge.edge_type if hasattr(edge, "edge_type") else edge.get("edge_type")
            src = edge.src if hasattr(edge, "src") else edge.get("src")
            dst = edge.dst if hasattr(edge, "dst") else edge.get("dst")
            if edge_type == "depends_on":
                deps.setdefault(src, []).append(dst)
        return deps

    def _extract_support_edges(
        self, shadow: ShadowFingerprintGraph,
    ) -> dict[str, list[str]]:
        """Build a supports adjacency map from shadow graph edges.

        Returns {belief_id -> [action_ids]} for edges of type 'supports'.
        """
        supports: dict[str, list[str]] = {}
        for edge in shadow.edges:
            edge_type = edge.edge_type if hasattr(edge, "edge_type") else edge.get("edge_type")
            src = edge.src if hasattr(edge, "src") else edge.get("src")
            dst = edge.dst if hasattr(edge, "dst") else edge.get("dst")
            if edge_type == "supports":
                supports.setdefault(src, []).append(dst)
        return supports

    def _transitive_deps(
        self,
        belief_id: str,
        dep_edges: dict[str, list[str]],
        max_depth: int = 10,
    ) -> set[str]:
        """Compute transitive dependencies of a belief via BFS."""
        visited: set[str] = set()
        queue = [belief_id]
        depth = 0
        while queue and depth < max_depth:
            next_queue: list[str] = []
            for nid in queue:
                if nid in visited:
                    continue
                visited.add(nid)
                for dep in dep_edges.get(nid, []):
                    if dep not in visited:
                        next_queue.append(dep)
            queue = next_queue
            depth += 1
        visited.discard(belief_id)  # exclude self
        return visited

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    def _best_primary_pair(
        self,
        alt_id: str,
        primary_set: set[str],
        belief_views: dict[str, _BeliefView],
    ) -> str:
        """Pick the best primary candidate to pair with an alternative for probe design."""
        alt_view = belief_views.get(alt_id)
        if alt_view is None or not primary_set:
            return next(iter(primary_set)) if primary_set else alt_id

        # Prefer same target object
        for pid in primary_set:
            pv = belief_views.get(pid)
            if pv and pv.target_object == alt_view.target_object:
                return pid

        return next(iter(primary_set))

    def _max_tiebreaker_probes(self) -> int:
        """Get max tiebreaker probes from config or default."""
        if self.config is not None:
            if hasattr(self.config, "probe"):
                return getattr(self.config.probe, "max_tiebreaker_probes", 2)
            return getattr(self.config, "max_tiebreaker_probes", 2)
        return 2

    def _build_rationale(
        self,
        primary_set: set[str],
        alternative_ids: list[str],
        belief_views: dict[str, _BeliefView],
        probes: list[ProbeProposal],
    ) -> str:
        """Build a human-readable rationale for the adversarial result."""
        parts: list[str] = []

        if not alternative_ids:
            parts.append("No viable alternative attributions found.")
            return " ".join(parts)

        parts.append(
            f"Challenged {len(primary_set)} primary attribution(s) with "
            f"{len(alternative_ids)} alternative(s)."
        )

        for alt_id in alternative_ids[:3]:
            bv = belief_views.get(alt_id)
            if bv:
                parts.append(
                    f"Alternative '{alt_id}' ({bv.belief_type}, {bv.responsibility}) "
                    f"targets '{bv.target_object}'."
                )

        if probes:
            parts.append(
                f"Designed {len(probes)} discrimination probe(s) to resolve the conflict."
            )
        else:
            parts.append("Could not design discriminating probes; deferring to primary.")

        return " ".join(parts)
