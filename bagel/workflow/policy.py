"""Default engineering workflow policy for BAGEL CLI and Genesis missions.

This module turns the founder workflow into a reusable runtime contract. The
policy is intentionally provider-agnostic and project-agnostic: users can
override it, but ordinary developers get strong git discipline, progress
tracking, review gates, bounded delegation, and autonomy safety by default.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, model_validator

from bagel.schemas.base import StrictBaseModel


class GitPolicy(StrictBaseModel):
    enabled: bool = True
    commit_strategy: Literal["phase_or_slice", "manual", "off"] = "phase_or_slice"
    require_reviewable_commits: bool = True
    prefer_small_commits: bool = True
    require_status_before_commit: bool = True
    forbid_destructive_global_ops: bool = True
    protected_patterns: list[str] = [
        ".git/**",
        ".env",
        ".env.*",
        "**/*secret*",
        "**/*credential*",
        "runs/**/events.sqlite",
    ]


class ProgressPolicy(StrictBaseModel):
    enabled: bool = True
    progress_path: str = ".bagel/progress.md"
    review_dir: str = ".bagel/reviews"
    audit_dir: str = ".bagel/audits"
    max_context_summary_lines: int = 80
    update_before_compaction: bool = True
    update_after_phase: bool = True
    include_open_risks: bool = True
    include_next_steps: bool = True


class ReviewPolicy(StrictBaseModel):
    enabled: bool = True
    run_background_reviews: bool = True
    after_each_phase: bool = True
    before_final_delivery: bool = True
    strongest_model_role: str = "adversarial_auditor"
    blocking_severity: Literal["critical", "high", "medium"] = "critical"
    require_independent_context: bool = True
    require_written_report: bool = True


class DelegationPolicy(StrictBaseModel):
    enabled: bool = True
    max_parallel_agents: int = 3
    max_exploration_rounds: int = 4
    require_disjoint_write_scopes: bool = True
    main_agent_owns_core_logic: bool = True
    require_agent_boundary_statement: bool = True
    require_parent_review_of_agent_code: bool = True
    allow_background_exploration: bool = True


class PlanningPolicy(StrictBaseModel):
    require_codebase_scan_before_edits: bool = True
    require_interface_boundary_check: bool = True
    require_existing_pattern_preference: bool = True
    require_test_plan_for_shared_surface: bool = True
    forbid_duplicate_parallel_modules: bool = True


class MultiModelPolicy(StrictBaseModel):
    enabled: bool = True
    require_provider_diversity_for_reviews: bool = False
    brainstorm_roles: list[str] = ["executor", "primary_auditor", "adversarial_auditor"]
    review_roles: list[str] = ["primary_auditor", "adversarial_auditor"]
    fallback_order: list[str] = ["claude", "openai", "deepseek", "glm", "minimax", "kimi", "ollama"]


class AutonomyPolicy(StrictBaseModel):
    default_mode: Literal["vibe", "agentic", "yolo_safe"] = "agentic"
    vibe_max_turns_without_user: int = 2
    agentic_max_minutes_without_checkpoint: int = 60
    yolo_safe_max_minutes_without_checkpoint: int = 180
    require_hard_safety_gates_in_yolo: bool = True
    allow_fast_path_for_small_fixes: bool = True
    fast_path_max_target_files: int = 3
    fast_path_requires_tests_or_lint: bool = True


class ExperienceSurfacesPolicy(StrictBaseModel):
    vibe: Literal["minimal", "compact"] = "minimal"
    agentic: Literal["attribution_dashboard", "checklist_hud"] = "attribution_dashboard"
    yolo_safe: Literal["checklist_hud", "attribution_dashboard"] = "checklist_hud"


class ExperiencePolicy(StrictBaseModel):
    mental_model: Literal["attribution_matrix"] = "attribution_matrix"
    surfaces: ExperienceSurfacesPolicy = Field(default_factory=ExperienceSurfacesPolicy)
    event_vocabulary: list[str] = [
        "goal",
        "belief",
        "evidence",
        "action",
        "checkpoint",
        "risk",
        "review",
        "cost",
    ]
    debate_mode: Literal["off", "summary", "expanded"] = "summary"
    noise_budget: Literal["low", "medium", "high"] = "low"
    raw_log_collapse: bool = True
    progressive_disclosure: bool = True
    unify_tool_git_test_model_events: bool = True
    always_show: list[str] = [
        "current_goal",
        "current_phase",
        "next_action",
        "risk_level",
        "verification_state",
        "cost_budget",
        "rollback_state",
    ]
    fast_path_attribution: Literal["action_attribution", "goal_risk_verification"] = "action_attribution"
    fast_path_skip_full_graph_when_low_risk: bool = True
    escalate_to_full_attribution_when: list[str] = [
        "reviewable_change",
        "protected_path_touched",
        "high_risk",
        "cross_module_change",
    ]
    escalate_to_genesis_when: list[str] = [
        "long_horizon_task",
        "multi_phase_plan_required",
        "explicit_user_request",
        "checkpoint_recovery_needed",
    ]
    require_attribution_for_reviewable_changes: bool = True

    @model_validator(mode="before")
    @classmethod
    def _compatibility_mapping(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        surfaces = normalized.get("surfaces")
        if not isinstance(surfaces, dict):
            surfaces = {}
        else:
            surfaces = dict(surfaces)

        if "vibe_surface" in normalized and "vibe" not in surfaces:
            surfaces["vibe"] = normalized.pop("vibe_surface")
        if "agentic_surface" in normalized and "agentic" not in surfaces:
            surfaces["agentic"] = normalized.pop("agentic_surface")
        if "yolo_safe_surface" in normalized and "yolo_safe" not in surfaces:
            surfaces["yolo_safe"] = normalized.pop("yolo_safe_surface")
        if surfaces:
            normalized["surfaces"] = surfaces

        if "debate_surface" in normalized and "debate_mode" not in normalized:
            normalized["debate_mode"] = normalized.pop("debate_surface")
        if "collapse_raw_logs_by_default" in normalized and "raw_log_collapse" not in normalized:
            normalized["raw_log_collapse"] = normalized.pop("collapse_raw_logs_by_default")
        return normalized

    def surface_for_mode(self, mode: Literal["vibe", "agentic", "yolo_safe"]) -> str:
        if mode == "vibe":
            return self.surfaces.vibe
        if mode == "yolo_safe":
            return self.surfaces.yolo_safe
        return self.surfaces.agentic


class WorkflowPolicy(StrictBaseModel):
    version: int = 1
    name: str = "bagel-default-engineering"
    git: GitPolicy = Field(default_factory=GitPolicy)
    progress: ProgressPolicy = Field(default_factory=ProgressPolicy)
    review: ReviewPolicy = Field(default_factory=ReviewPolicy)
    delegation: DelegationPolicy = Field(default_factory=DelegationPolicy)
    planning: PlanningPolicy = Field(default_factory=PlanningPolicy)
    multi_model: MultiModelPolicy = Field(default_factory=MultiModelPolicy)
    autonomy: AutonomyPolicy = Field(default_factory=AutonomyPolicy)
    experience: ExperiencePolicy = Field(default_factory=ExperiencePolicy)

    def to_runtime_metadata(self) -> dict:
        return self.model_dump(mode="json")


def _candidate_policy_paths(root: Path) -> list[Path]:
    return [
        root / ".bagel" / "workflow.yaml",
        root / "bagel.workflow.yaml",
        Path("configs") / "workflows" / "default_engineering.yaml",
    ]


def load_workflow_policy(root: Path | None = None, path: Path | None = None) -> WorkflowPolicy:
    """Load workflow policy from project override or packaged default."""
    root = root or Path.cwd()
    candidates = [path] if path else _candidate_policy_paths(root)
    for candidate in candidates:
        if candidate and candidate.exists():
            data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
            return WorkflowPolicy.model_validate(data)
    return WorkflowPolicy()


def ensure_workflow_scaffold(root: Path, policy: WorkflowPolicy | None = None) -> Path:
    """Create `.bagel/workflow.yaml` if absent and return its path."""
    policy = policy or WorkflowPolicy()
    target = root / ".bagel" / "workflow.yaml"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(workflow_policy_to_yaml(policy), encoding="utf-8")
    return target


def workflow_policy_to_yaml(policy: WorkflowPolicy) -> str:
    """Render policy as stable YAML for editing and round-tripping."""
    return yaml.safe_dump(policy.model_dump(mode="json"), sort_keys=False)


def workflow_experience_contract(policy: WorkflowPolicy) -> str:
    """Render user-facing unified experience contract for CLI surfaces."""
    exp = policy.experience
    always_show = ", ".join(exp.always_show)
    full_attribution = ", ".join(exp.escalate_to_full_attribution_when)
    genesis_upgrade = ", ".join(exp.escalate_to_genesis_when)
    lines = [
        "# BAGEL Unified Experience Contract",
        f"- Mental model: {exp.mental_model}",
        (
            f"- Surfaces: vibe={exp.surfaces.vibe}; agentic={exp.surfaces.agentic}; "
            f"yolo_safe={exp.surfaces.yolo_safe}; active={exp.surface_for_mode(policy.autonomy.default_mode)}"
        ),
        (
            f"- Display policy: noise={exp.noise_budget}; progressive_disclosure={exp.progressive_disclosure}; "
            f"debate={exp.debate_mode}; raw_logs_collapsed={exp.raw_log_collapse}"
        ),
        f"- Single-screen contract (always_show): {always_show}",
        (
            f"- Fast path attribution: {exp.fast_path_attribution}; "
            f"skip_full_graph_low_risk={exp.fast_path_skip_full_graph_when_low_risk}"
        ),
        f"- Upgrade to full attribution when: {full_attribution}",
        f"- Upgrade to Genesis when: {genesis_upgrade}",
        "- Reserved entry points: bagel exec (vibe fast path, TODO), bagel create/status/report (mission lifecycle, TODO)",
    ]
    return "\n".join(lines)


def workflow_context_for_prompt(policy: WorkflowPolicy) -> str:
    """Render a compact system-context fragment for CLI tasks."""
    exp = policy.experience
    lines = [
        "# BAGEL Engineering Workflow Policy",
        f"- Mode: {policy.autonomy.default_mode}",
        f"- Git: {policy.git.commit_strategy}; reviewable_commits={policy.git.require_reviewable_commits}",
        f"- Progress: {policy.progress.progress_path}; max_summary_lines={policy.progress.max_context_summary_lines}",
        f"- Review: background={policy.review.run_background_reviews}; blocking={policy.review.blocking_severity}",
        f"- Delegation: max_parallel_agents={policy.delegation.max_parallel_agents}; disjoint_write_scopes={policy.delegation.require_disjoint_write_scopes}",
        f"- Planning: scan_before_edits={policy.planning.require_codebase_scan_before_edits}; interface_check={policy.planning.require_interface_boundary_check}",
        f"- Multi-model: enabled={policy.multi_model.enabled}; review_roles={', '.join(policy.multi_model.review_roles)}",
        f"- Fast path: enabled={policy.autonomy.allow_fast_path_for_small_fixes}; max_target_files={policy.autonomy.fast_path_max_target_files}",
        (
            f"- Experience surfaces: mental_model={exp.mental_model}; vibe={exp.surfaces.vibe}; "
            f"agentic={exp.surfaces.agentic}; yolo_safe={exp.surfaces.yolo_safe}"
        ),
        (
            f"- Experience budget: noise={exp.noise_budget}; debate={exp.debate_mode}; "
            f"collapse_raw_logs={exp.raw_log_collapse}; progressive_disclosure={exp.progressive_disclosure}"
        ),
        (
            f"- Attribution routing: fast_path={exp.fast_path_attribution}; "
            f"full_attribution_when={', '.join(exp.escalate_to_full_attribution_when)}"
        ),
        f"- Genesis upgrade when: {', '.join(exp.escalate_to_genesis_when)}",
        "",
        "Operational rules:",
        "1. Prefer the repository's existing architecture and interfaces before editing.",
        "2. Keep progress state concise, current, and sufficient for context recovery.",
        "3. Use independent review for phase/final gates; continue non-overlapping work while reviews run.",
        "4. Delegate only bounded, disjoint work; parent agent must review core code changes.",
        "5. Make changes reviewable and reversible; never use destructive global git/file operations.",
        "6. In fast-path fixes, minimize ceremony but preserve protected paths and verification.",
        "7. Present tool, git, test, model, review, and sandbox activity through one attribution vocabulary.",
        (
            "8. Use progressive disclosure and single-screen contract: show goal, phase, next action, risk, "
            "verification, cost, and rollback before raw logs."
        ),
    ]
    return "\n".join(lines)
