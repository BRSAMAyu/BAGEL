"""Completion Horizon — defines what "done" means for a Genesis mission.

Prevents infinite iteration by defining must_include items,
explicitly excluded items, and stopping triggers.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class CompletionHorizon:
    """Defines when a Genesis mission is considered complete."""
    definition: str = ""           # e.g. "MVP, 可演示的完整第一版"
    must_include: list[str] = field(default_factory=list)
    explicitly_excludes: list[str] = field(default_factory=list)
    stopping_trigger: list[str] = field(default_factory=list)
    per_phase_budget_hours: dict[str, float] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_complete(self, completed_items: list[str]) -> bool:
        """Check if all must_include items have been delivered."""
        for item in self.must_include:
            if item not in completed_items:
                return False
        return True

    def should_stop_early(self, signals: list[str]) -> bool:
        """Check if any stopping trigger has been fired."""
        return any(trigger in signals for trigger in self.stopping_trigger)

    def is_excluded(self, item: str) -> bool:
        """Check if an item is in the explicit exclusion list."""
        return item in self.explicitly_excludes

    def phase_budget_exceeded(self, phase_id: str, elapsed_hours: float) -> bool:
        """Check if a phase has exceeded its time budget."""
        budget = self.per_phase_budget_hours.get(phase_id, 0.0)
        return budget > 0 and elapsed_hours > budget

    def to_markdown(self) -> str:
        lines = [
            "# Completion Horizon",
            f"**Definition:** {self.definition}",
            "",
        ]
        if self.must_include:
            lines.append("## Must Include")
            for item in self.must_include:
                lines.append(f"- [ ] {item}")
            lines.append("")
        if self.explicitly_excludes:
            lines.append("## Explicitly Excludes")
            for item in self.explicitly_excludes:
                lines.append(f"- ~~{item}~~")
            lines.append("")
        if self.stopping_trigger:
            lines.append("## Stopping Triggers")
            for trigger in self.stopping_trigger:
                lines.append(f"- {trigger}")
            lines.append("")
        return "\n".join(lines)


def load_horizon(path: Path) -> CompletionHorizon:
    """Load Completion Horizon from YAML or JSON file."""
    if not path.exists():
        raise FileNotFoundError(f"Horizon file not found: {path}")
    raw = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        data = yaml.safe_load(raw)
    else:
        data = json.loads(raw)
    return CompletionHorizon(**data)


def save_horizon(path: Path, horizon: CompletionHorizon) -> None:
    """Save Completion Horizon to file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix in (".yaml", ".yml"):
        path.write_text(yaml.dump(horizon.__dict__, default_flow_style=False), encoding="utf-8")
    else:
        path.write_text(json.dumps(horizon.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")


def scaffold_mvp_horizon() -> CompletionHorizon:
    """Scaffold a standard MVP completion horizon."""
    return CompletionHorizon(
        definition="MVP, 可向真实用户演示的完整第一版",
        must_include=[
            "all_p0_value_slices_runnable_end_to_end",
            "all_p1_value_slices_runnable_or_stubbed_with_clear_label",
            "core_happy_path_has_zero_dead_ends",
            "app_builds_successfully",
            "deployment_path_documented",
        ],
        explicitly_excludes=[
            "advanced_analytics",
            "full_performance_optimization",
            "enterprise_admin_panel",
            "p3_polish_features",
        ],
        stopping_trigger=[
            "acceptance_oracle_passes",
            "no_p0_p1_open_issues",
            "no_critical_stubs_remaining",
            "all_committed_slices_verified",
        ],
    )