from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from bagel.schemas.belief import BeliefCommit


MAX_SUPPORT_ACTIONS = 4


@dataclass(frozen=True)
class BNFCheckResult:
    compliant: bool
    violations: list[str]
    composite_exception: bool = False


def check_bnf_compliance(belief: BeliefCommit | Any, *, max_support_actions: int = MAX_SUPPORT_ACTIONS) -> BNFCheckResult:
    """Validate the minimal Belief Normal Form needed for attribution.

    BAGEL v2.1 requires attribution candidates to be single-role, single-failure
    hypotheses with an explicit falsification family. The current schema does
    not expose formal Role/FailureMode fields, so the gate maps the invariant to
    existing runtime fields conservatively:
    - identity.causal_role must name exactly one role;
    - belief_type/claim must not encode multiple independent failure mechanisms;
    - falsification_condition must be executable enough to distinguish the claim;
    - support action fan-in is bounded unless the belief is an explicit composite.
    """
    violations: list[str] = []
    identity = getattr(belief, "identity", {}) or {}
    if hasattr(identity, "model_dump"):
        identity = identity.model_dump(mode="json")
    role = str(identity.get("causal_role", "")).strip() if isinstance(identity, dict) else ""
    target = str(identity.get("target_object", "")).strip() if isinstance(identity, dict) else ""
    claim = str(getattr(belief, "claim", "")).strip()
    falsification = str(getattr(belief, "falsification_condition", "")).strip()

    if not role:
        violations.append("missing_role")
    elif _looks_composite(role):
        violations.append("multiple_roles")

    if not target:
        violations.append("missing_target")

    if not claim:
        violations.append("missing_claim")
    elif _looks_multi_failure(claim):
        violations.append("multiple_failure_modes")

    if not falsification:
        violations.append("missing_falsification_family")
    elif _looks_vague_falsification(falsification):
        violations.append("vague_falsification_family")

    if len(getattr(belief, "supported_actions", []) or []) > max_support_actions:
        violations.append("too_many_support_actions")

    composite_exception = _is_valid_composite_exception(belief, violations)
    return BNFCheckResult(
        compliant=not violations or composite_exception,
        violations=[] if composite_exception else violations,
        composite_exception=composite_exception,
    )


def _looks_composite(text: str) -> bool:
    lowered = text.lower()
    return bool(re.search(r"\b(and|or|/|\+|×|x)\b", lowered))


def _looks_multi_failure(claim: str) -> bool:
    lowered = claim.lower()
    separators = len(re.findall(r"\b(and|or|plus|also|while)\b|[;+]|×", lowered))
    mechanism_terms = sum(
        1
        for token in ("shape", "dtype", "api", "auth", "state", "config", "dependency", "timeout")
        if token in lowered
    )
    return separators >= 2 and mechanism_terms >= 2


def _looks_vague_falsification(text: str) -> bool:
    lowered = text.lower()
    if len(lowered.split()) < 3:
        return True
    vague = {"works", "fixed", "better", "correct", "passes"}
    return lowered in vague


def _is_valid_composite_exception(belief: BeliefCommit | Any, violations: list[str]) -> bool:
    if "multiple_failure_modes" not in violations:
        return False
    metadata: dict[str, Any] = {}
    for item in getattr(belief, "valid_while_structured", []) or []:
        if isinstance(item, dict):
            metadata.update(item)
    markers = {
        str(metadata.get("composite_belief", "")).lower(),
        str(metadata.get("requires_joint_mechanism", "")).lower(),
        str(getattr(belief, "responsibility", "")),
    }
    has_marker = "true" in markers or "explicit_driver" in markers and "composite" in belief.claim.lower()
    identity = getattr(belief, "identity", {}) or {}
    if hasattr(identity, "model_dump"):
        identity = identity.model_dump(mode="json")
    target = str(identity.get("target_object", "")).strip() if isinstance(identity, dict) else ""
    has_single_target = bool(target)
    has_falsification = not _looks_vague_falsification(str(getattr(belief, "falsification_condition", "")))
    bounded_support = len(getattr(belief, "supported_actions", []) or []) <= MAX_SUPPORT_ACTIONS
    return has_marker and has_single_target and has_falsification and bounded_support
