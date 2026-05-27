from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from bagel.schemas.base import StrictBaseModel, new_id


class ActionProposal(StrictBaseModel):
    action_id: str = Field(default_factory=lambda: new_id("a"))
    action_type: Literal[
        "code_edit",
        "test_run",
        "shell_command",
        "probe_execution",
        "repo_inspection",
        "static_analysis",
    ]
    intent: str
    supported_by_beliefs: list[str]
    expected_effect: str
    required_checks: list[str] = []
    risk: Literal["low", "medium", "high"] = "medium"
    target_files: list[str] = []
    command: str | None = None
    patch: str | None = None
    status: Literal["proposed", "executed", "failed", "succeeded", "stale"] = "proposed"
    materialized_fingerprint: str | None = None
    parent_workspace_snapshot: str | None = None

    @model_validator(mode="after")
    def validate_action(self) -> "ActionProposal":
        if self.risk in {"medium", "high"} and not self.supported_by_beliefs:
            raise ValueError("medium/high impact actions must reference at least one belief")
        if self.action_type in {"shell_command", "test_run"} and not self.command:
            raise ValueError("command is required for shell/test actions")
        if self.action_type == "code_edit" and not self.patch:
            raise ValueError("patch is required for code_edit actions")
        return self
