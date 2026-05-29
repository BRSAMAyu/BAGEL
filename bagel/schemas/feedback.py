from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class FeedbackNode(StrictBaseModel):
    feedback_id: str = Field(default_factory=lambda: new_id("y"))
    source: Literal["pytest", "unittest", "compiler", "static_analyzer", "coverage", "sandbox", "custom_test", "manual_oracle"]
    result: Literal["passed", "failed", "error", "timeout", "skipped"]
    raw_output_ref: str
    signal_quality: Literal[
        "valid_signal",
        "noisy_signal",
        "environment_error",
        "insufficient_signal",
        "timeout",
        "timeout_sut",
        "timeout_infra",
        "flaky_signal",
    ]
    observed_summary: str
    touched_files: list[str] = []
    failure_units: list[str] = []
    related_actions: list[str] = []
    exit_code: int | None = None
    duration_ms: int | None = None
    volatility_index: float = 0.0
    reexecution_count: int = 1
