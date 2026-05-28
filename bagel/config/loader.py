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
    meta_budget_fraction: float = 0.30


class ArbiterConfig(StrictBaseModel):
    theta_low: float = 0.5
    theta_high: float = 1.0
    entropy_threshold: float = 1.0
    temperature: float = 1.0
    alpha_survival: float = 0.5
    tau_conflict: float = 1.5


class ProbeConfig(StrictBaseModel):
    max_probes_per_failure: int = 3
    timeout_seconds: int = 60
    require_sanity_check: bool = True
    preflight_type_profiling: bool = True
    volatility_reexecutions: int = 3
    max_tiebreaker_probes: int = 2


class RevisionConfig(StrictBaseModel):
    max_topological_impact: int = 8
    cascade_risk_threshold: float = 0.6
    lazy_stale_marking: bool = True
    use_shadow_worktree: bool = True


class StaticAnalysisConfig(StrictBaseModel):
    identity_fallback: str = "lexical_structural_hybrid"
    extract_necessity_max_distance: int = 2
    extract_necessity_max_new_beliefs: int = 5


class ModelRoleConfig(StrictBaseModel):
    provider: Literal["none", "minimax", "glm", "mock", "claude", "openai", "ollama"] = "none"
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
