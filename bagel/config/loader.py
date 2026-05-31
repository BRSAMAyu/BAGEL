from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field

from bagel.schemas.base import StrictBaseModel


class RuntimeConfig(StrictBaseModel):
    max_iterations: int = 20
    max_tokens: int = 200000
    max_wall_time_minutes: int = 60
    snapshot_isolation: bool = True
    runs_dir: Path = Path("runs")
    meta_budget_fraction: float = 0.10
    profile: Literal["safe_mode", "performance_mode"] = "safe_mode"
    max_active_beliefs: int = 64
    max_active_actions: int = 96
    max_frontier_size: int = 128
    max_auditor_calls_per_cycle: int = 2
    gamma_fig_warning_threshold: float = 1.0
    container_isolation: bool = False
    max_repair_tool_calls: int = 5
    tool_loop_timeout_seconds: int | None = None
    enable_no_progress_early_stop: bool = True
    max_consecutive_no_improve_iterations: int = 2


class ArbiterConfig(StrictBaseModel):
    theta_low: float = 0.5
    theta_high: float = 1.0
    entropy_threshold: float = 1.0
    temperature: float = 1.0
    alpha_survival: float = 0.5
    tau_conflict: float = 1.5
    threshold_gate_low: float = 0.45
    threshold_gate_high: float = 0.80
    lambda_aggregate: float = 0.45
    lambda_shift: float = 0.30
    lambda_bridge: float = 0.20
    lambda_diversity: float = 0.05
    theta_attribution: float = 0.5


class ProbeConfig(StrictBaseModel):
    max_probes_per_failure: int = 3
    timeout_seconds: int = 60
    require_sanity_check: bool = True
    preflight_type_profiling: bool = True
    volatility_reexecutions: int = 3
    max_tiebreaker_probes: int = 2
    probe_mode: Literal["adversarial", "random"] = "adversarial"


class RevisionConfig(StrictBaseModel):
    max_topological_impact: int = 8
    cascade_risk_threshold: float = 0.6
    lazy_stale_marking: bool = True
    use_shadow_worktree: bool = True
    residual_risk_threshold: float = 0.5
    verification_quality_default: float = 0.7
    residual_risk_nu: float = 1.3
    critical_uncovered_lambda: float = 0.25
    theta_regression: float = 0.0
    theta_fidelity: float = 0.6


class StaticAnalysisConfig(StrictBaseModel):
    identity_fallback: str = "lexical_structural_hybrid"
    extract_necessity_max_distance: int = 2
    extract_necessity_max_new_beliefs: int = 5
    omitted_audit_enabled: bool = True
    shadow_graph_projection: bool = True


class ModelRoleConfig(StrictBaseModel):
    provider: Literal["none", "minimax", "glm", "mock", "claude", "openai", "ollama", "deepseek"] = "none"
    model: str = "MiniMax-M2.7"
    enabled: bool = False
    api_key_env: str = "OPENAI_API_KEY"
    base_url: str = "https://api.minimaxi.com/v1"
    temperature: float = 1.0
    top_p: float = 0.95
    max_completion_tokens: int = 2048
    timeout_seconds: int = 120
    max_retries: int = 2
    allow_deterministic_fallback: bool = True
    reasoning_split: bool = True
    input_cost_per_m_tokens: float = 0.0
    output_cost_per_m_tokens: float = 0.0


class BagelConfig(StrictBaseModel):
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)
    arbiter: ArbiterConfig = Field(default_factory=ArbiterConfig)
    probe: ProbeConfig = Field(default_factory=ProbeConfig)
    revision: RevisionConfig = Field(default_factory=RevisionConfig)
    static_analysis: StaticAnalysisConfig = Field(default_factory=StaticAnalysisConfig)
    models: dict[str, ModelRoleConfig] = Field(default_factory=dict)


def load_config(path: Path | None = None) -> BagelConfig:
    if path is None:
        return BagelConfig()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return BagelConfig.model_validate(data)
