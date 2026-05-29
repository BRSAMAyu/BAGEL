from __future__ import annotations

from collections import Counter
import re

from bagel.schemas.feedback import FeedbackNode


FAILURE_RESULTS = {"failed", "error", "timeout"}
QUALITY_WEIGHTS = {
    "valid_signal": 1.0,
    "noisy_signal": 0.2,
    "flaky_signal": 0.2,
    "timeout": 0.0,
    "timeout_sut": 0.7,
    "timeout_infra": 0.0,
    "environment_error": 0.0,
    "insufficient_signal": 0.0,
}


def signal_quality_weight(feedback: FeedbackNode) -> float:
    return QUALITY_WEIGHTS.get(feedback.signal_quality, 0.0) * max(0.0, 1.0 - feedback.volatility_index)


def estimate_interventional_feedback_shift(
    before: list[FeedbackNode],
    after: list[FeedbackNode],
    belief_target: str = "",
) -> float:
    """Topology-aware finite-sample feedback shift estimator.

    BAGEL v2.1 keeps the v1.2 statistical honesty (no fake mutual information)
    but measures the movement of concrete failure units instead of only the
    scalar pass/fail probability.  This makes delayed/cascaded failures less
    likely to dominate attribution when the actual failed unit changed.
    """
    if not _has_usable_feedback(before) or not _has_usable_feedback(after):
        return 0.0
    return weighted_jaccard_shift(before, after, belief_target=belief_target)


def estimate_discrete_tvd(before: list[FeedbackNode], after: list[FeedbackNode]) -> float:
    before_dist = _weighted_distribution(before)
    after_dist = _weighted_distribution(after)
    keys = set(before_dist) | set(after_dist)
    return 0.5 * sum(abs(after_dist.get(key, 0.0) - before_dist.get(key, 0.0)) for key in keys)


def failure_units(feedback: FeedbackNode) -> list[str]:
    """Extract deterministic failure units from feedback.

    The runtime treats artifacts/logs as anchors, not attribution targets.  A
    unit is therefore a test node, assertion line, traceback location, or a
    compact summary token that can be compared across interventions.
    """
    if feedback.failure_units:
        return [unit for unit in feedback.failure_units if unit]
    summary = feedback.observed_summary or feedback.result
    units: list[str] = []
    for line in summary.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if "::" in clean or "assert" in clean.lower() or "error" in clean.lower() or "fail" in clean.lower():
            units.append(clean[:240])
    if units:
        return units[:20]
    tokens = [token for token in re.split(r"[^A-Za-z0-9_:/.-]+", summary) if len(token) >= 4]
    return tokens[:12] or [feedback.result]


def weighted_jaccard_shift(
    before: list[FeedbackNode],
    after: list[FeedbackNode],
    *,
    belief_target: str = "",
) -> float:
    before_units = _failed_unit_distribution(before, belief_target)
    after_units = _failed_unit_distribution(after, belief_target)
    if not before_units and not after_units:
        return 0.0
    if not before_units or not after_units:
        return 1.0
    keys = set(before_units) | set(after_units)
    numerator = sum(min(before_units.get(key, 0.0), after_units.get(key, 0.0)) for key in keys)
    denominator = sum(max(before_units.get(key, 0.0), after_units.get(key, 0.0)) for key in keys)
    if denominator <= 0:
        return 0.0
    return max(0.0, min(1.0, 1.0 - numerator / denominator))


def estimate_improve(
    before: list[FeedbackNode],
    after: list[FeedbackNode],
    *,
    belief_target: str = "",
    regression_penalty: float = 1.5,
) -> float:
    """Estimate whether an intervention improved feedback instead of merely changing it."""
    before_units = _failed_unit_distribution(before, belief_target)
    after_units = _failed_unit_distribution(after, belief_target)
    if not before_units and not after_units:
        return 0.0
    removed = sum(max(0.0, before_units.get(key, 0.0) - after_units.get(key, 0.0)) for key in set(before_units))
    introduced = sum(max(0.0, after_units.get(key, 0.0) - before_units.get(key, 0.0)) for key in set(after_units))
    scale = max(1.0, sum(before_units.values()), sum(after_units.values()))
    return max(-1.0, min(1.0, (removed - regression_penalty * introduced) / scale))


def _weighted_failure_probability(feedbacks: list[FeedbackNode]) -> float:
    total = sum(signal_quality_weight(item) for item in feedbacks)
    if total <= 0:
        return 0.0
    failures = sum(signal_quality_weight(item) for item in feedbacks if item.result in FAILURE_RESULTS)
    return failures / total


def _weighted_distribution(feedbacks: list[FeedbackNode]) -> dict[str, float]:
    weights: Counter[str] = Counter()
    for item in feedbacks:
        weights[item.result] += signal_quality_weight(item)
    total = sum(weights.values())
    if total <= 0:
        return {}
    return {key: value / total for key, value in weights.items()}


def _weighted_unit_distribution(feedbacks: list[FeedbackNode], belief_target: str = "") -> dict[str, float]:
    weights: Counter[str] = Counter()
    root_counts: Counter[str] = Counter()
    for item in feedbacks:
        quality = signal_quality_weight(item)
        if quality <= 0:
            continue
        units = failure_units(item)
        for unit in units:
            key = f"{item.result}:{unit}"
            root_counts[_unit_root(key)] += 1
            weights[key] += quality * _specificity_weight(unit) * _localization_weight(unit, belief_target)

    adjusted: dict[str, float] = {}
    for unit, value in weights.items():
        # Anti-cascade damping: repeated generic roots are less informative.
        adjusted[unit] = value / max(1.0, root_counts[_unit_root(unit)] ** 0.5)
    total = sum(adjusted.values())
    if total <= 0:
        return {}
    return {key: value / total for key, value in adjusted.items()}


def _specificity_weight(unit: str) -> float:
    lowered = unit.lower()
    score = 0.55
    if "::" in unit:
        score += 0.2
    if "assert" in lowered:
        score += 0.15
    if re.search(r"\bline\s+\d+|\:\d+\b", lowered):
        score += 0.1
    if any(token in lowered for token in ("traceback", "exception", "error", "failed")):
        score += 0.1
    return min(1.0, score)


def _localization_weight(unit: str, belief_target: str) -> float:
    if not belief_target:
        return 1.0
    target_tokens = {
        token
        for token in re.split(r"[^A-Za-z0-9_]+", belief_target.lower())
        if len(token) >= 4
    }
    if not target_tokens:
        return 1.0
    unit_lower = unit.lower()
    overlap = sum(1 for token in target_tokens if token in unit_lower)
    return min(1.0, 0.45 + 0.2 * overlap)


def _unit_root(unit: str) -> str:
    if "::" in unit:
        return unit.split("::", 1)[0]
    return re.sub(r"\d+", "<n>", unit.lower())[:80]


def _failed_unit_distribution(feedbacks: list[FeedbackNode], belief_target: str = "") -> dict[str, float]:
    return _weighted_unit_distribution([item for item in feedbacks if item.result in FAILURE_RESULTS], belief_target)


def _has_usable_feedback(feedbacks: list[FeedbackNode]) -> bool:
    return any(signal_quality_weight(item) > 0 for item in feedbacks)
