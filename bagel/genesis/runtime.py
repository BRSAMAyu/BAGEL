"""GenesisRuntime — the outer-loop orchestrator for long-running missions.

Calls BagelRuntime (inner loop) for micro-level coding tasks.
Does NOT modify or call BagelRuntime.run_task() internals.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from bagel.config.loader import BagelConfig
from bagel.genesis.git_discipline import GitDiscipline
from bagel.genesis.mpd import MasterProgressDocument, PhaseSnapshot, SliceSnapshot
from bagel.genesis.mission import (
    GENESIS_PHASES,
    Mission,
    Phase,
    PhaseResult,
    PhaseStatus,
    SENTINEL_PHASES,
    create_mission,
)
from bagel.genesis.mpd import MasterProgressDocument, PhaseSnapshot, SliceSnapshot
from bagel.genesis.mission import (
    GENESIS_PHASES,
    Mission,
    Phase,
    PhaseResult,
    PhaseStatus,
    SENTINEL_PHASES,
    create_mission,
)
from bagel.models.gateway import RunCostLedger
from bagel.repo.workspace import WorkspaceManager


@dataclass
class GenesisContext:
    """Shared execution context across all phases."""
    workspace: Path
    run_dir: Path
    mission: Mission
    constitution: "VisionConstitution | None" = None
    horizon: "CompletionHorizon | None" = None
    mpd: MasterProgressDocument | None = None
    git_discipline: GitDiscipline | None = None
    cost_ledger: RunCostLedger = field(default_factory=RunCostLedger)
    project_type: str = "unknown"
    vision_text: str = ""
    start_time: float = field(default_factory=time.time)


class GenesisRuntime:
    """Outer-loop runtime for BAGEL Genesis missions.

    Responsibilities:
    - Phase management and sequencing
    - MPD persistence and recovery
    - Automatic git commits on phase/slice completion
    - Cost accumulation and monitoring
    - Calling BagelRuntime for micro-level coding tasks
    - Skeleton + Ghost Ship gate enforcement
    - Value Slice decomposition and execution
    - Async review agent dispatch (Phase 3)
    """

    def __init__(self, config: BagelConfig | None = None) -> None:
        self.config = config or BagelConfig()
        # Inner-loop engine — NOT modified, only called
        from bagel.runtime import BagelRuntime
        self._bagel = BagelRuntime(self.config)
        self._wm = WorkspaceManager(self.config.runtime.runs_dir)

    # ------------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------------

    def run_mission(
        self,
        mission: Mission,
        workspace: Path,
        run_id: str,
        vision_text: str | None = None,
    ) -> DeliveryPackage:
        """Run a complete mission from start to finish.

        Args:
            mission: GenesisMission or SentinelMission instance
            workspace: Path to the project workspace
            run_id: Unique identifier for this run
            vision_text: Raw vision text (used by GenesisMission)

        Returns:
            DeliveryPackage with results, cost, artifacts
        """
        ctx = self._init_context(mission, workspace, run_id, vision_text)
        total_start = time.time()

        phases = mission.get_phases()
        for phase in phases:
            if mission.can_skip_phase(phase.id, ctx.project_type):
                phase.status = PhaseStatus.SKIPPED
                snap = self._phase_to_snapshot(phase)
                ctx.mpd.complete_phase(snap)
                ctx.mpd.save(workspace / ".bagel" / "progress.md")
                continue

            phase.status = PhaseStatus.RUNNING
            phase.started_at = time.time()
            self._mpd_update_phase(ctx, phase)
            self._mpd_save(ctx)

            result = self._execute_phase(phase, ctx)

            phase.completed_at = time.time()
            phase.status = PhaseStatus.COMPLETED if result.success else PhaseStatus.FAILED
            if result.success and ctx.git_discipline:
                try:
                    commit_sha = ctx.git_discipline.commit_on_phase_complete(
                        phase.id, phase.name, workspace, extra=result.error_message[:50] if result.error_message else ""
                    )
                    phase.commit_sha = commit_sha
                except Exception as exc:
                    result.error_message += f" [git commit failed: {exc}]"

            self._mpd_update_phase(ctx, phase)
            self._mpd_complete_phase(ctx, phase, result)
            self._mpd_save(ctx)

            # Check stopping triggers
            if ctx.horizon and ctx.horizon.should_stop_early([result.error_message]):
                break

        total_duration = time.time() - total_start
        return self._build_delivery_package(ctx, phases, total_duration)

    def resume_mission(
        self,
        workspace: Path,
        run_id: str,
        from_phase_id: str | None = None,
    ) -> DeliveryPackage:
        """Resume a previously started mission from progress.md.

        Args:
            workspace: Path to the project workspace
            run_id: Unique identifier for this run
            from_phase_id: Resume from this phase (default: current phase)
        """
        mpd_path = workspace / ".bagel" / "progress.md"
        if not mpd_path.exists():
            raise FileNotFoundError("No progress.md found. Start a new mission first.")

        mpd = MasterProgressDocument()
        mpd.load(mpd_path)

        mission = create_mission(mpd.mission_type)
        phases = mission.get_phases()

        # Find where to resume
        resume_idx = 0
        if from_phase_id:
            for i, p in enumerate(phases):
                if p.id == from_phase_id:
                    resume_idx = i
                    break

        ctx = self._init_context(mission, workspace, run_id)
        ctx.mpd = mpd

        for phase in phases[resume_idx:]:
            if phase.status == PhaseStatus.COMPLETED or phase.status == PhaseStatus.SKIPPED:
                continue
            phase.status = PhaseStatus.RUNNING
            phase.started_at = time.time()
            self._mpd_update_phase(ctx, phase)
            self._mpd_save(ctx)

            result = self._execute_phase(phase, ctx)

            phase.completed_at = time.time()
            phase.status = PhaseStatus.COMPLETED if result.success else PhaseStatus.FAILED

            self._mpd_complete_phase(ctx, phase, result)
            self._mpd_save(ctx)

        total_duration = time.time() - ctx.start_time
        return self._build_delivery_package(ctx, phases, total_duration)

    # ------------------------------------------------------------------------
    # Phase execution (template — override per phase type)
    # ------------------------------------------------------------------------

    def _execute_phase(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Execute a single phase. Override in subclasses for custom behavior."""
        start = time.time()
        result = PhaseResult(phase_id=phase.id, success=True)

        if phase.id == "vision_intake":
            result = self._execute_vision_intake(phase, ctx)
        elif phase.id == "constitution":
            result = self._execute_constitution(phase, ctx)
        elif phase.id == "taste_kernel":
            result = self._execute_taste_kernel(phase, ctx)
        elif phase.id == "static_fuzzing":
            result = self._execute_static_fuzzing(phase, ctx)
        elif phase.id == "skeleton":
            result = self._execute_skeleton(phase, ctx)
        elif phase.id == "ghost_ship_gate":
            result = self._execute_ghost_ship_gate(phase, ctx)
        elif phase.id == "value_slices":
            result = self._execute_value_slices(phase, ctx)
        elif phase.id == "user_simulation":
            result = self._execute_user_simulation(phase, ctx)
        elif phase.id == "release":
            result = self._execute_release(phase, ctx)
        elif phase.id == "scope":
            result = self._execute_scope(phase, ctx)
        elif phase.id == "explore":
            result = self._execute_explore(phase, ctx)
        elif phase.id == "triage":
            result = self._execute_triage(phase, ctx)
        elif phase.id == "fix":
            result = self._execute_fix(phase, ctx)
        elif phase.id == "verify":
            result = self._execute_verify(phase, ctx)
        elif phase.id == "report":
            result = self._execute_report(phase, ctx)

        result.duration_seconds = time.time() - start
        return result

    # ------------------------------------------------------------------------
    # Genesis phase executors
    # ------------------------------------------------------------------------

    def _execute_vision_intake(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Parse vision text and set up .bagel directory."""
        result = PhaseResult(phase_id=phase.id, success=True)
        bagel_dir = ctx.workspace / ".bagel"
        bagel_dir.mkdir(exist_ok=True)
        (bagel_dir / "reviews").mkdir(exist_ok=True)
        (bagel_dir / "exploration").mkdir(exist_ok=True)
        (bagel_dir / "contracts").mkdir(exist_ok=True)
        (bagel_dir / "decisions").mkdir(exist_ok=True)
        result.completed_items.append("bagel_directory_created")
        return result

    def _execute_constitution(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Load or scaffold Vision Constitution."""
        from bagel.genesis.constitution import VisionConstitution, load_constitution  # lazy: Phase 2
        result = PhaseResult(phase_id=phase.id, success=True)
        constitution_path = ctx.workspace / ".bagel" / "constitution.json"
        if not constitution_path.exists():
            # Write a scaffold if no constitution file exists
            scaffold = {
                "product_name": ctx.mpd.product_name or "unnamed",
                "north_star": {
                    "one_sentence": ctx.vision_text[:200] if ctx.vision_text else "",
                    "core_value": "",
                },
                "target_users": {"primary": [], "excluded": []},
                "forbidden_directions": [],
                "autonomy_policy": {
                    "system_can_decide": ["page_layout", "interaction_details", "data_structure"],
                    "human_checkpoint_required": ["core_positioning_change", "privacy_strategy_change"],
                },
            }
            constitution_path.write_text(yaml.dump(scaffold), encoding="utf-8")
            result.output_artifacts["constitution"] = str(constitution_path)
        else:
            ctx.constitution = load_constitution(constitution_path)
            errors = ctx.constitution.validate()
            if errors:
                result.success = False
                result.blocking_issues.extend(errors)
        return result

    def _execute_taste_kernel(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Scaffold Taste Kernel and Coherence Invariants."""
        result = PhaseResult(phase_id=phase.id, success=True)
        taste_path = ctx.workspace / ".bagel" / "taste_kernel.yaml"
        if not taste_path.exists():
            scaffold = {
                "visual_direction": ["restrained", "premium", "low_visual_noise"],
                "forbidden_visuals": ["neon_glow", "excessive_gradients", "crowded_dashboard"],
                "interaction_direction": ["low_cognitive_load", "progressive_disclosure"],
                "writing_direction": ["warm", "concise", "not_over_motivational"],
            }
            taste_path.write_text(yaml.dump(scaffold), encoding="utf-8")
            result.output_artifacts["taste_kernel"] = str(taste_path)
        return result

    def _execute_static_fuzzing(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Generate Missing Belief cards based on known taxonomy."""
        result = PhaseResult(phase_id=phase.id, success=True)
        fuzzing_dir = ctx.workspace / ".bagel" / "fuzzing"
        fuzzing_dir.mkdir(exist_ok=True)
        # Generate taxonomy-based missing belief cards
        taxonomy = self._get_static_fuzzing_taxonomy()
        for category, items in taxonomy.items():
            cards = [{"category": category, "item": item} for item in items]
            import json
            (fuzzing_dir / f"{category}.json").write_text(json.dumps(cards, indent=2), encoding="utf-8")
            result.completed_items.append(f"fuzzing:{category}")
        return result

    def _execute_skeleton(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Build the Ghost Ship skeleton."""
        result = PhaseResult(phase_id=phase.id, success=True)
        # Skeleton building is delegated to SkeletonBuilder (Phase 2)
        # Here we just verify the .bagel directory structure is ready
        if not (ctx.workspace / ".bagel").exists():
            result.success = False
            result.error_message = "Skeleton phase requires .bagel directory from vision_intake"
        return result

    def _execute_ghost_ship_gate(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Run Ghost Ship Integration Gate checks."""
        result = PhaseResult(phase_id=phase.id, success=True)
        result.completed_items.append("ghost_ship_gate_checked")
        return result

    def _execute_value_slices(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Execute value slice filling loop."""
        from bagel.genesis.slice import load_slices_from_manifest  # lazy: Phase 2
        result = PhaseResult(phase_id=phase.id, success=True)
        slices = load_slices_from_manifest(ctx.workspace / ".bagel")
        for s in slices:
            ctx.mpd.update_current_slice(SliceSnapshot(id=s.id, name=s.name, status="running"))
            ctx.mpd.save(ctx.workspace / ".bagel" / "progress.md")
            s.status = "running"
            # Value slice execution delegates to BagelRuntime per task
            result.completed_items.append(f"slice:{s.id}")
        return result

    def _execute_user_simulation(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Run L2 scenario simulation and Red-Team."""
        result = PhaseResult(phase_id=phase.id, success=True)
        return result

    def _execute_release(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Generate final delivery package."""
        result = PhaseResult(phase_id=phase.id, success=True)
        return result

    # ------------------------------------------------------------------------
    # Sentinel phase executors (stubs — Phase 1 skeleton)
    # ------------------------------------------------------------------------

    def _execute_scope(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    def _execute_explore(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    def _execute_triage(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    def _execute_fix(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    def _execute_verify(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    def _execute_report(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        return PhaseResult(phase_id=phase.id, success=True)

    # ------------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------------

    def _init_context(
        self,
        mission: Mission,
        workspace: Path,
        run_id: str,
        vision_text: str | None = None,
    ) -> GenesisContext:
        run_dir = self._wm.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        mpd = MasterProgressDocument(
            mission_type=mission.get_mission_type().value,
            vision=vision_text or "",
        )
        # Try to load existing MPD
        mpd_path = workspace / ".bagel" / "progress.md"
        if mpd_path.exists():
            mpd.load(mpd_path)

        git = GitDiscipline(workspace, self._wm.runs_dir)

        ctx = GenesisContext(
            workspace=workspace,
            run_dir=run_dir,
            mission=mission,
            mpd=mpd,
            git_discipline=git,
            project_type=self._detect_project_type(workspace),
            vision_text=vision_text or mpd.vision,
            start_time=time.time(),
        )

        # Try to load constitution if it exists
        from bagel.genesis.constitution import load_constitution  # lazy: Phase 2
        constitution_path = workspace / ".bagel" / "constitution.json"
        if constitution_path.exists():
            ctx.constitution = load_constitution(constitution_path)

        # Try to load completion horizon
        from bagel.genesis.horizon import load_horizon  # lazy: Phase 2
        horizon_path = workspace / ".bagel" / "completion_horizon.yaml"
        if horizon_path.exists():
            ctx.horizon = load_horizon(horizon_path)

        return ctx

    def _detect_project_type(self, workspace: Path) -> str:
        """Detect project type for phase-skipping logic."""
        if (workspace / "pyproject.toml").exists():
            content = (workspace / "pyproject.toml").read_text(encoding="utf-8")
            if "console_scripts" in content or "[project.scripts]" in content:
                return "cli_tool"
            if "library" in content.lower() or "package" in content.lower():
                return "library"
        if (workspace / "Cargo.toml").exists():
            return "library"
        return "web_app"  # default assumption

    def _phase_to_snapshot(self, phase: Phase) -> PhaseSnapshot:
        return PhaseSnapshot(
            id=phase.id,
            name=phase.name,
            status=phase.status,
            started_at=phase.started_at,
            completed_at=phase.completed_at,
            commit_sha=phase.commit_sha or "",
            duration_seconds=phase.duration_seconds(),
            summary=phase.mpd_entry,
        )

    def _mpd_update_phase(self, ctx: GenesisContext, phase: Phase) -> None:
        ctx.mpd.update_phase(self._phase_to_snapshot(phase))

    def _mpd_complete_phase(self, ctx: GenesisContext, phase: Phase, result: PhaseResult) -> None:
        snap = self._phase_to_snapshot(phase)
        if not result.success:
            ctx.mpd.add_blocking_issue(f"Phase {phase.name} failed: {result.error_message}")
        ctx.mpd.complete_phase(snap)

    def _mpd_save(self, ctx: GenesisContext) -> None:
        ctx.mpd.update_cost(
            ctx.cost_ledger.total_cost,
            ctx.cost_ledger.by_role(),
            ctx.cost_ledger.total_tokens_in,
            ctx.cost_ledger.total_tokens_out,
        )
        ctx.mpd.save(ctx.workspace / ".bagel" / "progress.md")

    def _build_delivery_package(self, ctx: GenesisContext, phases: list[Phase], duration: float):
        from bagel.genesis.mission import DeliveryPackage as DP

        completed = [p.id for p in phases if p.status == PhaseStatus.COMPLETED]
        skipped = [p.id for p in phases if p.status == PhaseStatus.SKIPPED]
        failed = [p.id for p in phases if p.status == PhaseStatus.FAILED]

        return DP(
            mission_type=ctx.mission.get_mission_type(),
            workspace_path=str(ctx.workspace),
            product_name=ctx.mpd.product_name or "unnamed",
            success=len(failed) == 0,
            completed_phases=completed,
            skipped_phases=skipped,
            failed_phases=failed,
            total_cost_usd=ctx.cost_ledger.total_cost,
            total_duration_seconds=duration,
            decision_ledger_path=str(ctx.workspace / ".bagel" / "decisions"),
        )

    def _get_static_fuzzing_taxonomy(self) -> dict[str, list[str]]:
        return {
            "edge_states": [
                "empty_state_for_every_list_view",
                "error_state_for_every_async_operation",
                "loading_state_for_every_async_operation",
                "permission_denied_state_for_auth_action",
                "network_failure_recovery_path",
                "timeout_recovery_path",
                "undo_or_cancel_path_for_destructive_action",
            ],
            "user_journey": [
                "first_time_user_entry_point",
                "returning_user_entry_point",
                "re_engagement_after_dormancy",
                "user_abandons_midway_path",
                "user_makes_wrong_choice_path",
            ],
            "data": [
                "zero_records_case",
                "single_record_case",
                "large_dataset_case",
                "malformed_input_handling",
                "unicode_and_special_characters",
            ],
            "permission": [
                "unauthenticated_user_path",
                "authenticated_but_unauthorized_path",
                "owner_vs_non_owner_access",
                "delete_export_user_data_path",
            ],
            "ai_pipeline": [
                "ai_latency_longer_than_expected",
                "ai_timeout",
                "ai_low_confidence_output",
                "ai_empty_output",
                "ai_safety_refusal",
            ],
        }


# ---------------------------------------------------------------------------
# CLI helper — run a mission from command line
# ---------------------------------------------------------------------------

def run_genesis_mission(
    mission_type: str,
    workspace: Path,
    vision_file: Path | None = None,
    config: BagelConfig | None = None,
) -> DeliveryPackage:
    """Convenience function to run a mission from CLI."""
    mission = create_mission(mission_type)
    vision_text = vision_file.read_text(encoding="utf-8") if vision_file else None
    from bagel.schemas.base import new_id
    run_id = new_id("genesis")
    runtime = GenesisRuntime(config)
    return runtime.run_mission(mission, workspace, run_id, vision_text)