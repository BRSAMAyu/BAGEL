"""Model Router — risk-based task routing with zero LLM calls.

Uses local risk scoring (file count, complexity, public API exposure, blame
hotspots, dependency depth) to select the appropriate model for each step.
Small model is used ONLY for ambiguous user intent classification.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bagel.config.loader import BagelConfig, ModelRoleConfig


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
        """Compute weighted risk score 0.0 to 1.0."""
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
    model_config: ModelRoleConfig | None = None


# Hard-coded risk multipliers for specific file/description patterns
HIGH_RISK_PATTERNS = [
    "payment", "billing", "charge", "invoice",
    "auth", "login", "password", "token", "session",
    "migration", "schema", "database",
    "config", "setting", "environment",
]


class ModelRouter:
    """Routes tasks to appropriate models based on local risk scoring."""

    def __init__(self, config: BagelConfig) -> None:
        self._config = config
        self._models = config.models

    def route(self, analysis: TaskAnalysis) -> RoutingDecision:
        # Check hard rules first
        hard_risk = self._check_hard_rules(analysis)
        if hard_risk is not None:
            return hard_risk

        risk = analysis.risk_score
        if risk < 0.3:
            return self._make_decision("fast", risk, "Low risk task")
        elif risk < 0.7:
            return self._make_decision("medium", risk, "Medium risk task")
        else:
            return self._make_decision("strong", risk, "High risk task")

    def _check_hard_rules(self, analysis: TaskAnalysis) -> RoutingDecision | None:
        keywords = analysis.description_keywords or []
        paths = analysis.file_paths or []
        all_text = " ".join(keywords + paths).lower()

        for pattern in HIGH_RISK_PATTERNS:
            if pattern in all_text:
                return self._make_decision(
                    "strong", 1.0,
                    f"Hard rule triggered: pattern '{pattern}' detected"
                )
        return None

    def _make_decision(self, tier: str, risk: float, reason: str) -> RoutingDecision:
        tier_to_role = {
            "fast": "executor",           # MiniMax-M2.7 / Haiku
            "medium": "primary_auditor",  # glm-5.1 / Sonnet
            "strong": "adversarial_auditor",  # Opus / strongest available
        }
        role = tier_to_role.get(tier, "executor")
        model_config = self._models.get(role) or self._models.get("executor")
        return RoutingDecision(
            tier=tier,
            risk_score=risk,
            reason=reason,
            model_config=model_config,
        )
