from __future__ import annotations

from bagel.schemas.base import StrictBaseModel


class TokenBudgetPartition(StrictBaseModel):
    max_tokens: int
    meta_budget_fraction: float = 0.10
    executor_tokens: int = 0
    meta_tokens: int = 0

    @property
    def meta_budget(self) -> int:
        return int(self.max_tokens * self.meta_budget_fraction)

    @property
    def remaining_executor_tokens(self) -> int:
        return max(0, self.max_tokens - self.meta_budget - self.executor_tokens)

    @property
    def meta_budget_exhausted(self) -> bool:
        return self.meta_tokens >= self.meta_budget

    def record(self, role: str, token_count: int) -> None:
        if role in {"primary_auditor", "adversarial_auditor", "probe_engine", "summarizer", "report_writer"}:
            self.meta_tokens += token_count
        else:
            self.executor_tokens += token_count

    def snapshot(self) -> dict:
        return {
            "max_tokens": self.max_tokens,
            "meta_budget": self.meta_budget,
            "meta_budget_fraction": self.meta_budget_fraction,
            "executor_tokens": self.executor_tokens,
            "meta_tokens": self.meta_tokens,
            "remaining_executor_tokens": self.remaining_executor_tokens,
            "meta_budget_exhausted": self.meta_budget_exhausted,
        }
