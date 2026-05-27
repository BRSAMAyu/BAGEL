from __future__ import annotations

from pydantic import Field

from bagel.schemas.base import StrictBaseModel


class FeedbackVolatilityIndex(StrictBaseModel):
    feedback_id: str
    total_runs: int = 1
    state_transitions: int = 0

    @property
    def volatility(self) -> float:
        if self.total_runs <= 1:
            return 0.0
        return self.state_transitions / (self.total_runs - 1)

    @property
    def damping_factor(self) -> float:
        return 1.0 - self.volatility
