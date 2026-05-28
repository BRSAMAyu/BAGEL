"""Vision Constitution — the supreme constraint document for a Genesis mission.

Loaded from .bagel/constitution.json, validated against the schema,
and injected as system prompt context for all model calls.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class VisionConstitution:
    """Product-level constraint document. Loaded from .bagel/constitution.json."""
    product_name: str = ""
    north_star: dict[str, str] = field(default_factory=dict)
    target_users: dict[str, list[str]] = field(default_factory=dict)
    forbidden_directions: list[str] = field(default_factory=list)
    autonomy_policy: dict[str, list[str]] = field(default_factory=dict)
    must_include: list[str] = field(default_factory=list)
    explicitly_excludes: list[str] = field(default_factory=list)
    stopping_trigger: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        """Return validation errors. Empty list = valid."""
        errors = []
        if not self.product_name:
            errors.append("product_name is required")
        if not self.north_star.get("one_sentence"):
            errors.append("north_star.one_sentence is required")
        if not self.north_star.get("core_value"):
            errors.append("north_star.core_value is required")
        ns = self.north_star.get("one_sentence", "")
        if ns and len(ns) > 300:
            errors.append("north_star.one_sentence should be under 300 characters")
        return errors

    def is_direction_forbidden(self, direction: str) -> bool:
        """Check if a direction is explicitly forbidden."""
        return direction in self.forbidden_directions

    def requires_human_checkpoint(self, decision_type: str) -> bool:
        """Check if a decision type requires human checkpoint per autonomy policy."""
        required_list = self.autonomy_policy.get("human_checkpoint_required", [])
        return any(d in decision_type for d in required_list)

    def system_can_decide(self, decision_type: str) -> bool:
        """Check if system can autonomously decide this type."""
        can_decide_list = self.autonomy_policy.get("system_can_decide", [])
        return any(d in decision_type for d in can_decide_list)

    def to_system_prompt(self) -> str:
        """Render constitution as a system prompt fragment."""
        lines = [
            "# Vision Constitution",
            f"**Product:** {self.product_name}",
            f"**One-Sentence:** {self.north_star.get('one_sentence', 'not set')}",
            f"**Core Value:** {self.north_star.get('core_value', 'not set')}",
        ]
        if self.target_users.get("primary"):
            lines.append(f"**Target Users:** {', '.join(self.target_users['primary'])}")
        if self.target_users.get("excluded"):
            lines.append(f"**Excluded:** {', '.join(self.target_users['excluded'])}")
        if self.forbidden_directions:
            lines.append("")
            lines.append("**Forbidden Directions:**")
            for d in self.forbidden_directions:
                lines.append(f"  - {d}")
        if self.autonomy_policy.get("human_checkpoint_required"):
            lines.append("")
            lines.append("**Requires Human Approval:**")
            for d in self.autonomy_policy["human_checkpoint_required"]:
                lines.append(f"  - {d}")
        return "\n".join(lines)


def load_constitution(path: Path) -> VisionConstitution:
    """Load Vision Constitution from JSON or YAML file."""
    if not path.exists():
        raise FileNotFoundError(f"Constitution file not found: {path}")
    raw = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        data = yaml.safe_load(raw)
    elif path.suffix == ".json":
        data = json.loads(raw)
    else:
        raise ValueError(f"Unsupported constitution file format: {path.suffix}")
    return VisionConstitution(**data)


def save_constitution(path: Path, constitution: VisionConstitution) -> None:
    """Save Vision Constitution to file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix in (".yaml", ".yml"):
        path.write_text(yaml.dump(constitution.__dict__, default_flow_style=False), encoding="utf-8")
    elif path.suffix == ".json":
        path.write_text(json.dumps(constitution.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        raise ValueError(f"Unsupported constitution file format: {path.suffix}")


def scaffold_constitution(
    product_name: str,
    one_sentence: str,
    core_value: str,
    target_primary: list[str] | None = None,
    forbidden_directions: list[str] | None = None,
) -> VisionConstitution:
    """Create a scaffolded Vision Constitution with defaults."""
    return VisionConstitution(
        product_name=product_name,
        north_star={"one_sentence": one_sentence, "core_value": core_value},
        target_users={"primary": target_primary or [], "excluded": []},
        forbidden_directions=forbidden_directions or [],
        autonomy_policy={
            "system_can_decide": [
                "page_layout", "interaction_details", "data_structure",
                "api_design", "component_split", "default_empty_state", "test_cases",
            ],
            "human_checkpoint_required": [
                "core_positioning_change", "privacy_strategy_change",
                "business_model_change", "delete_core_feature", "introduce_high_risk_dependency",
            ],
        },
    )