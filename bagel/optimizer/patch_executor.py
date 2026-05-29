from __future__ import annotations

import json
from pathlib import Path

from bagel.optimizer.improvement_planner import ImprovementPlan


class PatchExecutor:
    """Records auto-optimization plans and applies only safe config proposals.

    The executor intentionally does not modify benchmark data or success
    criteria. Theory-level prompt/semantic changes are recorded for human review.
    """

    def write_plan(self, plans: list[ImprovementPlan], path: Path) -> None:
        payload = [
            {
                "title": plan.title,
                "suspected_module": plan.suspected_module,
                "allowed_automatic": plan.allowed_automatic,
                "rationale": plan.rationale,
                "proposed_changes": plan.proposed_changes,
                "validation_commands": plan.validation_commands,
                "rollback_condition": plan.rollback_condition,
            }
            for plan in plans
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
