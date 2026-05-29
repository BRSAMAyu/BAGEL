"""Model Router — risk-based task routing with zero LLM calls.

Uses local risk scoring (file count, complexity, public API exposure, blame
hotspots, dependency depth) to select the appropriate model for each step.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from bagel.config.loader import BagelConfig, ModelRoleConfig


RoutingPolicy = Literal["cost_min", "quality_max", "latency_min", "adversarial_diversity", "budget_aware"]


@dataclass
class TaskAnalysis:
    file_count: int = 0
    cyclomatic_complexity: float = 0.0
    touches_public_api: bool = False
    is_blame_hotspot: bool = False
    dependency_depth: int = 0
    file_paths: list[str] | None = None
    description_keywords: list[str] | None = None

    @property
    def risk_score(self) -> float:
        weights = {
            "file_count": (min(self.file_count / 10.0, 1.0), 0.15),
            "complexity": (min(self.cyclomatic_complexity / 20.0, 1.0), 0.20),
            "public_api": (1.0 if self.touches_public_api else 0.0, 0.25),
            "hotspot": (1.0 if self.is_blame_hotspot else 0.0, 0.15),
            "deps": (min(self.dependency_depth / 10.0, 1.0), 0.25),
        }
        return sum(value * weight for value, weight in weights.values())


@dataclass
class RoutingDecision:
    tier: str          # "fast", "medium", "strong"
    risk_score: float
    reason: str
    role: str = ""     # which role was selected
    model_config: ModelRoleConfig | None = None


@dataclass
class RoutingLog:
    decisions: list[dict[str, Any]] = field(default_factory=list)

    def record(self, decision: RoutingDecision, role: str, context: str = "") -> None:
        self.decisions.append({
            "tier": decision.tier,
            "risk_score": decision.risk_score,
            "reason": decision.reason,
            "role": role,
            "context": context,
            "model": decision.model_config.model if decision.model_config else "none",
            "timestamp": time.time(),
        })

    def to_json(self) -> str:
        return json.dumps(self.decisions, indent=2)


HIGH_RISK_PATTERNS = [
    "payment", "billing", "charge", "invoice",
    "auth", "login", "password", "token", "session",
    "migration", "schema", "database",
    "config", "setting", "environment",
]

# Role-specific routing: maps runtime role to preferred tier
ROLE_TIERS: dict[str, str] = {
    "executor": "fast",
    "primary_auditor": "medium",
    "adversarial_auditor": "strong",
    "probe_generator": "fast",
    "summarizer": "fast",
    "reviewer": "strong",
}

# Policy overrides: shift tier thresholds
POLICY_THRESHOLDS: dict[RoutingPolicy, tuple[float, float]] = {
    "cost_min": (0.4, 0.8),          # More tasks go to fast
    "quality_max": (0.2, 0.5),       # More tasks go to strong
    "latency_min": (0.5, 0.9),       # Most tasks go to fast
    "adversarial_diversity": (0.3, 0.6),  # Balanced but auditor gets different model
    "budget_aware": (0.3, 0.7),      # Default
}


class ModelRouter:
    """Routes tasks to appropriate models based on local risk scoring."""

    def __init__(self, config: BagelConfig, policy: RoutingPolicy = "budget_aware") -> None:
        self._config = config
        self._models = config.models
        self._policy = policy
        self.log = RoutingLog()

    def route(self, analysis: TaskAnalysis) -> RoutingDecision:
        hard_risk = self._check_hard_rules(analysis)
        if hard_risk is not None:
            return hard_risk

        risk = analysis.risk_score
        low, high = POLICY_THRESHOLDS.get(self._policy, (0.3, 0.7))

        if risk < low:
            return self._make_decision("fast", risk, "Low risk task")
        elif risk < high:
            return self._make_decision("medium", risk, "Medium risk task")
        else:
            return self._make_decision("strong", risk, "High risk task")

    def route_for_role(self, role: str, analysis: TaskAnalysis | None = None) -> RoutingDecision:
        """Route for a specific runtime role, ignoring risk analysis for role-tier mapping."""
        tier = ROLE_TIERS.get(role, "fast")

        # If we have analysis, potentially upgrade
        if analysis and analysis.risk_score > 0.7:
            tier = "strong"

        # Adversarial diversity: if role is auditor, try different provider
        if self._policy == "adversarial_diversity" and role == "adversarial_auditor":
            # Pick a model from a different provider if available
            primary_provider = None
            exec_config = self._models.get("executor")
            if exec_config:
                primary_provider = exec_config.provider
            for name, cfg in self._models.items():
                if cfg.provider != primary_provider and cfg.enabled:
                    decision = RoutingDecision(
                        tier=tier, risk_score=analysis.risk_score if analysis else 0.0,
                        reason=f"Adversarial diversity: using {cfg.provider} instead of {primary_provider}",
                        role=role, model_config=cfg,
                    )
                    self.log.record(decision, role)
                    return decision

        decision = self._make_decision(tier, analysis.risk_score if analysis else 0.0, f"Role-based routing for {role}")
        decision.role = role
        self.log.record(decision, role)
        return decision

    def _check_hard_rules(self, analysis: TaskAnalysis) -> RoutingDecision | None:
        keywords = analysis.description_keywords or []
        paths = analysis.file_paths or []
        all_text = " ".join(keywords + paths).lower()

        for pattern in HIGH_RISK_PATTERNS:
            if pattern in all_text:
                return self._make_decision(
                    "strong", 1.0,
                    f"Hard rule: pattern '{pattern}' detected"
                )
        return None

    def _make_decision(self, tier: str, risk: float, reason: str) -> RoutingDecision:
        tier_to_role = {
            "fast": "executor",
            "medium": "primary_auditor",
            "strong": "adversarial_auditor",
        }
        role = tier_to_role.get(tier, "executor")
        model_config = self._models.get(role) or self._models.get("executor")
        return RoutingDecision(
            tier=tier,
            risk_score=risk,
            reason=reason,
            role=role,
            model_config=model_config,
        )


# ---------------------------------------------------------------------------
# Lazy Evaluation Hierarchy
# ---------------------------------------------------------------------------

@dataclass
class LazyTierMetrics:
    """Tracks which lazy evaluation tiers were activated during a run."""
    tier0_passive_ledger: int = 0
    tier1_structural_validation: int = 0
    tier2_local_attribution: int = 0
    tier3_high_conflict_audit: int = 0
    tier4_expensive_recovery: int = 0

    def record_activation(self, tier: int) -> None:
        if tier == 0:
            self.tier0_passive_ledger += 1
        elif tier == 1:
            self.tier1_structural_validation += 1
        elif tier == 2:
            self.tier2_local_attribution += 1
        elif tier == 3:
            self.tier3_high_conflict_audit += 1
        elif tier == 4:
            self.tier4_expensive_recovery += 1

    def total_activations(self) -> int:
        return (
            self.tier0_passive_ledger
            + self.tier1_structural_validation
            + self.tier2_local_attribution
            + self.tier3_high_conflict_audit
            + self.tier4_expensive_recovery
        )

    def gamma_fig_estimate(self, total_actions: int) -> float:
        """Estimate FIG overhead ratio from tier activations.

        Each tier has a cost weight relative to a baseline action.
        """
        if total_actions <= 0:
            return 0.0
        cost = (
            self.tier0_passive_ledger * 0.01   # Nearly free
            + self.tier1_structural_validation * 0.05  # Deterministic
            + self.tier2_local_attribution * 0.15  # Single LLM call
            + self.tier3_high_conflict_audit * 0.35  # Multi-auditor
            + self.tier4_expensive_recovery * 0.60  # Full retry
        )
        return cost / total_actions

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier0_passive": self.tier0_passive_ledger,
            "tier1_structural": self.tier1_structural_validation,
            "tier2_attribution": self.tier2_local_attribution,
            "tier3_audit": self.tier3_high_conflict_audit,
            "tier4_recovery": self.tier4_expensive_recovery,
        }


def select_lazy_tier(
    feedback_result: str,
    frontier_size: int,
    max_frontier: int,
    is_final_delivery: bool,
    entropy: float = 0.0,
    entropy_threshold: float = 1.0,
    meta_budget_remaining: bool = True,
) -> int:
    """Select which lazy evaluation tier to activate.

    Returns tier 0-4 based on context:
      0: Passive ledger (always on, no LLM)
      1: Structural validation (deterministic)
      2: Local attribution (on failure, single LLM)
      3: High-conflict audit (entropy/conflict threshold)
      4: Expensive recovery (broad retry, large context)
    """
    # Tier 0: Always on
    if feedback_result not in {"failed", "error", "timeout"}:
        return 0

    # Tier 1: Structural checks for any failure
    if not meta_budget_remaining:
        return 1

    # Tier 2: Local attribution on failure
    if frontier_size <= max_frontier * 0.5 and not is_final_delivery:
        return 2

    # Tier 3: High-conflict audit when entropy is high or frontier is large
    if entropy > entropy_threshold or frontier_size > max_frontier * 0.8:
        return 3

    # Tier 4: Expensive recovery for final delivery or extreme conditions
    if is_final_delivery:
        return 4

    return 2  # Default to local attribution

