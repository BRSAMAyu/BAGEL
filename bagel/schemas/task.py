from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class CodingTask(StrictBaseModel):
    task_id: str = Field(default_factory=lambda: new_id("task"))
    name: str
    repo_path: Path
    test_command: str
    description: str
    target_files: list[str] = []
    target_symbol: str | None = None
    success_pattern: str | None = None
    metadata: dict[str, Any] = {}
    base_commit: str | None = None
    multimodal_assets: dict[str, list[Path]] | None = None
    benchmark_source: str | None = None
    stage: str | None = None
    evaluation_spec: dict[str, Any] | None = None


class RepoMetadata(StrictBaseModel):
    language: str
    test_commands: list[str]
    package_manager: str | None = None
    source_roots: list[str]
    test_roots: list[str]
    dependency_files: list[str]
    env_hash: str | None = None


class AgentConfig(StrictBaseModel):
    name: str
    kind: Literal[
        "single_pass",
        "react",
        "reflexion",
        "fixed_multi_agent",
        "best_of_n",
        "best_of_n_verifier",
        "bagel_no_fig",
        "bagel_no_probe",
        "bagel_random_probe",
        "bagel_no_safe_revision",
        "bagel_no_precommit",
        "bagel_no_shadow_audit",
        "bagel_no_omitted_audit",
        "bagel_no_omitted_belief",
        "bagel_no_adversarial_probes",
        "bagel_no_heterogeneous_audit",
        "bagel_linear_evidence",
        "bagel_no_counterfactual_priming",
        "bagel_full",
        "direct_local_retry",
        "codex_like",
        "claude_like",
        "openhands_like",
    ]
    budget_iterations: int = 3
    n: int = 1
    options: dict[str, Any] = {}


class TaskResult(StrictBaseModel):
    run_id: str
    task_id: str
    success: bool
    final_patch: str
    metrics: dict[str, Any]
    report_path: str | None = None
    events_path: str | None = None


class ExperimentReport(StrictBaseModel):
    suite_id: str = Field(default_factory=lambda: new_id("suite"))
    results: list[TaskResult]
    metrics_table: list[dict[str, Any]]


class ValidationReport(StrictBaseModel):
    suite_id: str = Field(default_factory=lambda: new_id("val_suite"))
    results: list[TaskResult]
    metrics_table: list[dict[str, Any]]
    statistics: dict[str, Any] = Field(default_factory=dict)


class BridgeReport(StrictBaseModel):
    suite_id: str = Field(default_factory=lambda: new_id("bridge_suite"))
    results: list[TaskResult]
    metrics_table: list[dict[str, Any]]
    traces: list[dict[str, Any]] = Field(default_factory=list)

