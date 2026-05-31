"""GenesisRuntime — the outer-loop orchestrator for long-running missions.

Calls BagelRuntime (inner loop) for micro-level coding tasks.
Does NOT modify or call BagelRuntime.run_task() internals.
"""
from __future__ import annotations

import time
import threading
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
        self._bagel_lock = threading.Lock()
        self._wm = WorkspaceManager(self.config.runtime.runs_dir)
        self._review_orchestrator: "ReviewOrchestrator | None" = None
        self._decision_ledger: "GenesisDecisionLedger | None" = None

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

        # Initialize review orchestrator for async reviews
        from bagel.genesis.review import ReviewOrchestrator
        self._review_orchestrator = ReviewOrchestrator(
            reviews_dir=workspace / ".bagel" / "reviews",
            config=self.config,
        )

        # Initialize decision ledger
        from bagel.genesis.ledger import GenesisDecisionLedger
        self._decision_ledger = GenesisDecisionLedger(workspace / ".bagel" / "decisions")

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

            # Auto-checkpoint before each phase (§6.10 crash recovery)
            self._auto_checkpoint(ctx, phase)

            phase_checkpoint = self._current_git_head(workspace)
            result = self._execute_phase(phase, ctx)
            drift_result = self._enforce_phase_drift(ctx, phase, result, phase_checkpoint)
            if drift_result is not None and drift_result.halted:
                result.success = False
                result.error_message = (result.error_message + " " if result.error_message else "") + drift_result.alert
                result.blocking_issues.append(drift_result.alert)

            # Milestone self-audit (§6.10)
            if result.success and phase.id in {"skeleton", "value_slices", "release"}:
                self._milestone_self_audit(ctx, phase, result)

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

            # Record decision in ledger
            if self._decision_ledger:
                try:
                    from bagel.genesis.ledger import GenesisDecisionEntry
                    entry = GenesisDecisionEntry.model_validate({
                        "step_id": f"{phase.id}:{phase.status.value}",
                        "decision": f"Phase {phase.name} {phase.status.value}",
                        "reason": result.error_message[:200] if result.error_message else f"Completed {len(result.completed_items)} items",
                        "confidence": 0.9 if result.success else 0.3,
                        "phase_id": phase.id,
                        "decision_class": "B" if result.success else "D",
                        "outcome": "success" if result.success else "failed",
                    })
                    self._decision_ledger.record(entry)
                except Exception:
                    pass

            # Dispatch async review for completed phases
            if self._review_orchestrator and result.success:
                try:
                    diff = ""
                    if ctx.git_discipline:
                        diff = ctx.git_discipline.get_final_diff(ctx.workspace)
                    self._review_orchestrator.dispatch_review(
                        phase_id=phase.id,
                        phase_name=phase.name,
                        diff=diff,
                        mpd_snapshot=ctx.mpd.to_system_prompt(),
                    )
                except Exception:
                    pass

            # Check for critical review issues
            if self._review_orchestrator:
                critical = self._review_orchestrator.get_blocking_issues()
                if critical:
                    ctx.mpd.add_blocking_issue(f"Review found critical issues: {'; '.join(critical[:3])}")
                    self._mpd_save(ctx)

            # Check stopping triggers
            if not result.success:
                break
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

        # Restore phase statuses from MPD completed/skipped/failed lists
        completed_ids = {p.id for p in mpd.completed_phases}
        skipped_ids = {p.id for p in mpd.skipped_phases}
        failed_ids = {p.id for p in mpd.failed_phases}
        for phase in phases:
            if phase.id in completed_ids:
                phase.status = PhaseStatus.COMPLETED
            elif phase.id in skipped_ids:
                phase.status = PhaseStatus.SKIPPED
            elif phase.id in failed_ids:
                phase.status = PhaseStatus.FAILED

        # Find where to resume
        resume_idx = 0
        if from_phase_id:
            for i, p in enumerate(phases):
                if p.id == from_phase_id:
                    resume_idx = i
                    break
        else:
            # Resume from first non-completed, non-skipped phase
            for i, p in enumerate(phases):
                if p.status == PhaseStatus.PENDING or p.status == PhaseStatus.FAILED:
                    resume_idx = i
                    break
            else:
                # All phases completed
                resume_idx = len(phases)

        ctx = self._init_context(mission, workspace, run_id)
        ctx.mpd = mpd

        # §6.10 Restore state from checkpoint if available
        try:
            from bagel.runtime.checkpoints import CheckpointManager
            ckpt_dir = workspace / ".bagel" / "checkpoints"
            if ckpt_dir.exists():
                mgr = CheckpointManager(ckpt_dir, run_id=run_id)
                latest = mgr.latest()
                if latest:
                    # Restore accumulated cost/tokens from checkpoint
                    ctx.cost_ledger.total_cost = latest.total_cost
        except Exception:
            pass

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
            import json as _json
            constitution_path.write_text(_json.dumps(scaffold, indent=2, ensure_ascii=False), encoding="utf-8")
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
        from bagel.genesis.skeleton import SkeletonBuilder
        from bagel.genesis.stubs import StubRegistry, StubRecord
        result = PhaseResult(phase_id=phase.id, success=True)

        if not (ctx.workspace / ".bagel").exists():
            result.success = False
            result.error_message = "Skeleton phase requires .bagel directory from vision_intake"
            return result

        # Build constitution if not loaded
        if not ctx.constitution:
            from bagel.genesis.constitution import VisionConstitution
            ctx.constitution = VisionConstitution(
                product_name=ctx.mpd.product_name or "unnamed",
                north_star={"one_sentence": ctx.vision_text[:200] if ctx.vision_text else ""},
            )

        builder = SkeletonBuilder(ctx.constitution, ctx.workspace)
        skeleton_result = builder.build()
        if not skeleton_result.success:
            result.success = False
            result.error_message = skeleton_result.error_message
            return result

        # Register stubs in the StubRegistry
        registry = StubRegistry(ctx.workspace / ".bagel" / "stubs.json")
        for stub_id in skeleton_result.stubs_registered:
            registry.register(StubRecord.model_validate({
                "id": stub_id,
                "name": stub_id,
                "type": "api_stub",
            }))

        result.completed_items = skeleton_result.stubs_registered
        result.output_artifacts = skeleton_result.artifacts
        return result

    def _execute_ghost_ship_gate(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Run Ghost Ship Integration Gate checks."""
        from bagel.genesis.skeleton import SkeletonBuilder
        from bagel.genesis.coherence import CoherenceInvariantSet
        result = PhaseResult(phase_id=phase.id, success=True)

        # Build constitution if not loaded
        if not ctx.constitution:
            from bagel.genesis.constitution import VisionConstitution
            ctx.constitution = VisionConstitution(
                product_name=ctx.mpd.product_name or "unnamed",
                north_star={"one_sentence": ctx.vision_text[:200] if ctx.vision_text else ""},
            )

        # Run Ghost Ship gate checks
        builder = SkeletonBuilder(ctx.constitution, ctx.workspace)
        gate_result = builder.run_ghost_ship_gate()

        if not gate_result.all_passed:
            result.success = False
            result.error_message = gate_result.summary()
            result.blocking_issues = gate_result.failures
            return result

        # Run coherence hard gates
        coherence = CoherenceInvariantSet()
        coherence_passed, coherence_results = coherence.run_hard_gates(ctx.workspace)
        if not coherence_passed:
            failed_ids = [r.rule_id for r in coherence_results if not r.passed and r.enforcement == "hard_gate"]
            result.success = False
            result.error_message = f"Coherence hard gate violations: {failed_ids}"
            result.blocking_issues = failed_ids
            return result

        # Write coherence report
        report_dir = ctx.workspace / ".bagel" / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "coherence_report.md").write_text(
            coherence.render_report(coherence_results), encoding="utf-8"
        )

        result.completed_items.append("ghost_ship_gate_passed")
        result.completed_items.append("coherence_hard_gates_passed")
        result.output_artifacts["coherence_report"] = str(report_dir / "coherence_report.md")
        return result

    def _execute_value_slices(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Execute value slice filling loop using ParallelAgentCoordinator."""
        from bagel.genesis.slice import load_slices_from_manifest
        from bagel.genesis.coordinator import ParallelAgentCoordinator, AgentTask
        result = PhaseResult(phase_id=phase.id, success=True)
        slices = load_slices_from_manifest(ctx.workspace / ".bagel")

        if not slices:
            result.completed_items.append("no_slices_to_execute")
            return result

        coordinator = ParallelAgentCoordinator()
        from bagel.schemas.task import CodingTask as CT

        for s in slices:
            ctx.mpd.update_current_slice(SliceSnapshot(id=s.id, name=s.name, status="running"))
            ctx.mpd.save(ctx.workspace / ".bagel" / "progress.md")
            s.status = "running"

            # Partition work into main + parallel groups
            partition = coordinator.partition_work(s)

            # Execute via coordinator — one CodingTask per slice subtask, NOT per file
            # Bind current slice via default argument to avoid late-binding closure bug
            def _execute_task(task: "AgentTask", _slice: "ValueSlice" = s) -> "AgentResult":
                from bagel.genesis.coordinator import AgentResult
                task_files = task.target_files
                file_list = ", ".join(task_files)
                ct = CT(
                    name=f"{_slice.id}: {task.agent_id}",
                    repo_path=ctx.workspace,
                    test_command="python -m pytest -q",
                    description=f"Implement {file_list} for slice {_slice.id}: {_slice.user_goal}",
                    target_files=task_files,
                )
                try:
                    with self._bagel_lock:
                        task_result = self._bagel.run_task(ct)
                    task_success = task_result.success if hasattr(task_result, 'success') else True
                except Exception as exc:
                    task_success = False
                return AgentResult(
                    agent_id=task.agent_id,
                    success=task_success,
                    files_modified=task_files if task_success else [],
                )

            try:
                main_result, parallel_results = coordinator.execute_parallel(
                    partition, _execute_task,
                )
                merged = coordinator.merge_results(main_result, parallel_results)

                if merged["all_success"]:
                    s.mark_complete()
                    ctx.mpd.complete_slice(SliceSnapshot(
                        id=s.id, name=s.name, status="completed",
                    ))
                    result.completed_items.append(f"slice:{s.id}")
                else:
                    s.mark_failed("; ".join(merged["errors"]))
                    result.failed_items.append(f"slice:{s.id}")
                    result.blocking_issues.extend(merged["errors"])

            except Exception as exc:
                s.mark_failed(str(exc))
                result.failed_items.append(f"slice:{s.id}")

            # Git commit per slice
            if ctx.git_discipline and s.is_complete():
                try:
                    ctx.git_discipline.commit_on_slice_complete(s.id, ctx.workspace)
                except Exception:
                    pass

            ctx.mpd.save(ctx.workspace / ".bagel" / "progress.md")

        return result

    def _execute_user_simulation(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Run L1 deterministic checks, L2 scenario simulation, and Red-Team."""
        from bagel.genesis.simulation_l1 import L1DeterministicSimulator
        from bagel.genesis.simulation_l2 import L2ScenarioGenerator
        from bagel.genesis.redteam import RedTeamOracle
        from bagel.genesis.slice import load_slices_from_manifest
        result = PhaseResult(phase_id=phase.id, success=True)

        report_dir = ctx.workspace / ".bagel" / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)

        # L1 deterministic checks
        l1_sim = L1DeterministicSimulator()
        l1_report = l1_sim.run(ctx.workspace)
        l1_path = report_dir / "l1_simulation_report.md"
        l1_lines = ["# L1 Deterministic Simulation Report", ""]
        for check in l1_report.checks:
            icon = "PASS" if check.passed else "FAIL"
            l1_lines.append(f"[{icon}] {check.check_id}: {check.detail}")
        l1_path.write_text("\n".join(l1_lines), encoding="utf-8")
        result.completed_items.append("l1_simulation_complete")
        result.output_artifacts["l1_report"] = str(l1_path)

        if not l1_report.all_passed:
            result.blocking_issues.extend(l1_report.failed_check_ids())

        # L2 scenario generation
        slices = load_slices_from_manifest(ctx.workspace / ".bagel")
        if slices:
            l2_gen = L2ScenarioGenerator(ctx.workspace / ".bagel" / "simulations")
            scripts = l2_gen.generate(slices)
            result.completed_items.append(f"l2_scripts_generated:{len(scripts)}")

            # Run scripts if Playwright is available
            l2_report = l2_gen.run_scripts(scripts, ctx.workspace)
            l2_path = report_dir / "l2_simulation_report.md"
            l2_path.write_text(l2_gen.render_report(l2_report), encoding="utf-8")
            result.output_artifacts["l2_report"] = str(l2_path)

        # Red-Team counterfactual oracle
        if ctx.constitution:
            oracle = RedTeamOracle()
            redteam_report = oracle.run(slices, ctx.constitution)
            redteam_path = report_dir / "redteam_report.md"
            redteam_path.write_text(redteam_report.render_markdown(), encoding="utf-8")
            result.completed_items.append("redteam_complete")
            result.output_artifacts["redteam_report"] = str(redteam_path)

            # Block release if critical failures
            if not redteam_report.all_passed:
                result.success = False
                result.error_message = f"Red-Team found {len(redteam_report.critical_failures)} critical failures"
                result.blocking_issues.extend(
                    [a.attack for a in redteam_report.critical_failures]
                )

        return result

    def _execute_release(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Generate final delivery package with all reports."""
        from bagel.genesis.stubs import StubRegistry
        from bagel.genesis.coherence import CoherenceInvariantSet
        from bagel.genesis.ledger import GenesisDecisionLedger
        result = PhaseResult(phase_id=phase.id, success=True)

        report_dir = ctx.workspace / ".bagel" / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)

        # Stub closeout report
        registry = StubRegistry(ctx.workspace / ".bagel" / "stubs.json")
        closeout = registry.render_closeout_report()
        (report_dir / "stub_closeout_report.md").write_text(closeout, encoding="utf-8")
        result.output_artifacts["stub_closeout"] = str(report_dir / "stub_closeout_report.md")

        # Final coherence check
        coherence = CoherenceInvariantSet()
        _, coherence_results = coherence.run_hard_gates(ctx.workspace)
        coherence_report = coherence.render_report(coherence_results)
        (report_dir / "final_coherence_report.md").write_text(coherence_report, encoding="utf-8")
        result.output_artifacts["final_coherence"] = str(report_dir / "final_coherence_report.md")

        # Decision ledger summary
        ledger = GenesisDecisionLedger(ctx.workspace / ".bagel" / "decisions")
        ledger_summary = ledger.summary()
        result.output_artifacts["decision_ledger"] = str(ctx.workspace / ".bagel" / "decisions" / "decisions.jsonl")

        # Cost summary
        result.output_artifacts["cost_summary"] = f"${ctx.cost_ledger.total_cost:.4f}"

        result.completed_items.append("release_package_generated")
        return result

    # ------------------------------------------------------------------------
    # Sentinel phase executors (stubs — Phase 1 skeleton)
    # ------------------------------------------------------------------------

    def _execute_scope(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        result = PhaseResult(phase_id=phase.id, success=True)
        scope_dir = ctx.workspace / ".bagel" / "scope"
        scope_dir.mkdir(parents=True, exist_ok=True)
        result.completed_items.append("scope_defined")
        return result

    def _execute_explore(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Multi-round codebase exploration using ExplorationOrchestrator."""
        from bagel.genesis.exploration import ExplorationOrchestrator
        result = PhaseResult(phase_id=phase.id, success=True)

        orchestrator = ExplorationOrchestrator(ctx.workspace)
        report = orchestrator.run()

        # Write exploration report
        report_dir = ctx.workspace / ".bagel" / "exploration"
        report_dir.mkdir(parents=True, exist_ok=True)
        import json
        (report_dir / "exploration_report.json").write_text(
            json.dumps({
                "files_explored": report.files_explored,
                "rounds_completed": report.rounds_completed,
                "findings_count": len(report.findings),
                "entry_points": report.entry_points,
                "findings": [
                    {"file": f.file_path, "category": f.category,
                     "severity": f.severity, "description": f.description}
                    for f in report.findings[:50]
                ],
            }, indent=2), encoding="utf-8",
        )

        result.completed_items.append(f"explored_{report.files_explored}_files")
        result.completed_items.append(f"found_{len(report.findings)}_findings")
        result.output_artifacts["exploration_report"] = str(report_dir / "exploration_report.json")
        return result

    def _execute_triage(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Classify findings by severity and generate prioritized list."""
        import json
        result = PhaseResult(phase_id=phase.id, success=True)

        exploration_path = ctx.workspace / ".bagel" / "exploration" / "exploration_report.json"
        if exploration_path.exists():
            data = json.loads(exploration_path.read_text(encoding="utf-8"))
            findings = data.get("findings", [])
            by_severity = {"critical": 0, "high": 0, "medium": 0, "low": 0}
            for f in findings:
                sev = f.get("severity", "low")
                by_severity[sev] = by_severity.get(sev, 0) + 1
            result.completed_items.append(f"triaged_{len(findings)}_findings")

            triage_dir = ctx.workspace / ".bagel" / "triage"
            triage_dir.mkdir(parents=True, exist_ok=True)
            (triage_dir / "triage_report.json").write_text(
                json.dumps({"by_severity": by_severity, "findings": findings}, indent=2),
                encoding="utf-8",
            )
            result.output_artifacts["triage_report"] = str(triage_dir / "triage_report.json")
        return result

    def _execute_fix(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Generate fixes for triaged findings using BagelRuntime."""
        import json
        result = PhaseResult(phase_id=phase.id, success=True)

        triage_path = ctx.workspace / ".bagel" / "triage" / "triage_report.json"
        if not triage_path.exists():
            result.completed_items.append("no_triage_data_skipping_fix")
            return result

        data = json.loads(triage_path.read_text(encoding="utf-8"))
        findings = data.get("findings", [])
        if not findings:
            result.completed_items.append("no_findings_to_fix")
            return result

        # Group findings by file for efficient multi-file tasks
        by_file: dict[str, list[dict]] = {}
        for f in findings:
            fp = f.get("file", "unknown")
            by_file.setdefault(fp, []).append(f)

        fix_dir = ctx.workspace / ".bagel" / "fixes"
        fix_dir.mkdir(parents=True, exist_ok=True)

        for file_path, file_findings in by_file.items():
            if file_path == "unknown" or not (ctx.workspace / file_path).is_file():
                result.failed_items.append(f"fix_skipped_missing_file:{file_path}")
                continue
            descriptions = [f"{f.get('category', 'fix')}: {f.get('description', '')}" for f in file_findings]
            task_desc = f"Fix {len(file_findings)} finding(s) in {file_path}:\n" + "\n".join(f"- {d}" for d in descriptions)

            from bagel.schemas.task import CodingTask as CT
            ct = CT(
                name=f"fix:{file_path}",
                repo_path=ctx.workspace,
                test_command="python -m pytest -q",
                description=task_desc,
                target_files=[file_path],
            )
            try:
                task_result = self._bagel.run_task(ct)
                if task_result.success:
                    result.completed_items.append(f"fixed:{file_path}")
                else:
                    result.failed_items.append(f"fix_failed:{file_path}")
            except Exception as exc:
                result.failed_items.append(f"fix_error:{file_path}:{exc}")

        (fix_dir / "fix_report.json").write_text(
            json.dumps({
                "completed": result.completed_items,
                "failed": result.failed_items,
            }, indent=2), encoding="utf-8",
        )
        result.output_artifacts["fix_report"] = str(fix_dir / "fix_report.json")
        return result

    def _execute_verify(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Run tests to verify fixes. Gates on test results — failures block release."""
        import subprocess
        result = PhaseResult(phase_id=phase.id, success=True)

        # Detect test command from repo metadata
        test_command = "python -m pytest -q --tb=short"
        try:
            metadata = self._wm.detect_repo_metadata(ctx.workspace)
            if metadata.test_commands:
                test_command = metadata.test_commands[0]
        except Exception:
            pass

        try:
            # Execute tests INSIDE the sandbox, preserving isolation!
            res = self._bagel.sandbox.run_command(
                test_command,
                ctx.workspace,
                timeout=120,
                logs_dir=ctx.workspace / ".bagel" / "sandbox_logs",
            )
            if res.exit_code != 0:
                result.success = False
                result.error_message = f"Tests failed (exit code {res.exit_code}):\n{res.stderr[-500:]}"
                result.blocking_issues.append("test_failures_after_fix")
            result.completed_items.append(f"tests_exit_{res.exit_code}")
            result.output_artifacts["test_output"] = res.stdout[-2000:]
            if res.timed_out:
                result.success = False
                result.error_message = "Test verification timed out (120s)"
                result.blocking_issues.append("test_timeout")
        except FileNotFoundError:
            result.completed_items.append("no_pytest_available")
        return result

    def _execute_report(self, phase: Phase, ctx: GenesisContext) -> PhaseResult:
        """Generate comprehensive audit report."""
        import json
        result = PhaseResult(phase_id=phase.id, success=True)

        report_dir = ctx.workspace / ".bagel" / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)

        # Aggregate all findings
        all_findings = []
        for json_path in (ctx.workspace / ".bagel").rglob("*.json"):
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "findings" in data:
                    all_findings.extend(data["findings"])
            except Exception:
                pass

        summary = {
            "total_findings": len(all_findings),
            "by_severity": {},
            "by_category": {},
        }
        for f in all_findings:
            sev = f.get("severity", "unknown")
            cat = f.get("category", "unknown")
            summary["by_severity"][sev] = summary["by_severity"].get(sev, 0) + 1
            summary["by_category"][cat] = summary["by_category"].get(cat, 0) + 1

        (report_dir / "sentinel_audit_report.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8",
        )
        result.output_artifacts["audit_report"] = str(report_dir / "sentinel_audit_report.json")
        result.completed_items.append("audit_report_generated")
        return result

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

    def _current_git_head(self, workspace: Path) -> str | None:
        import subprocess
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.stdout.strip() if result.returncode == 0 else None
        except Exception:
            return None

    def _changed_files(self, workspace: Path) -> list[str]:
        import subprocess
        try:
            result = subprocess.run(
                ["git", "diff", "--name-only", "HEAD"],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return [line for line in result.stdout.splitlines() if line.strip()]
        except Exception:
            pass
        return []

    def _enforce_phase_drift(self, ctx: GenesisContext, phase: Phase, result: PhaseResult, checkpoint: str | None):
        if not ctx.constitution and not ctx.horizon:
            return None
        from bagel.genesis.anti_drift import AntiDriftProtocol

        constitution = ctx.constitution.model_dump(mode="json") if hasattr(ctx.constitution, "model_dump") else {}
        horizon = ctx.horizon.model_dump(mode="json") if hasattr(ctx.horizon, "model_dump") else {}
        protocol = AntiDriftProtocol(constitution=constitution, completion_horizon=horizon)
        report = protocol.check_drift(
            {
                "files_modified": self._changed_files(ctx.workspace),
                "decisions_made": result.completed_items + result.failed_items,
                "budget_used": ctx.cost_ledger.total_cost,
                "budget_total": getattr(self.config.runtime, "max_tokens", 1),
                "phase": phase.id,
                "elapsed_hours": (time.time() - ctx.start_time) / 3600.0,
            },
            phase_results=[{"completed_items": result.completed_items}],
        )
        return protocol.enforce(
            report,
            workspace=ctx.workspace,
            checkpoint=checkpoint,
            on_alert=lambda alert, _report: ctx.mpd.add_blocking_issue(alert) if ctx.mpd else None,
        )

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

    # ------------------------------------------------------------------
    # §6.10 Auto-checkpoint & milestone self-audit
    # ------------------------------------------------------------------

    def _auto_checkpoint(self, ctx: GenesisContext, phase: Phase) -> None:
        """Save a crash-recovery checkpoint before each phase.

        Uses the runtime's CheckpointManager so a crashed mission can be
        resumed from the last completed phase without losing progress.
        """
        try:
            from bagel.runtime.checkpoints import CheckpointManager
            ckpt_dir = ctx.workspace / ".bagel" / "checkpoints"
            mgr = CheckpointManager(ckpt_dir, run_id=ctx.run_id)
            mgr.create(
                label=f"before_{phase.id}",
                turn_number=0,
                completed_turns=0,
                total_tokens=ctx.cost_ledger.total_tokens_in + ctx.cost_ledger.total_tokens_out,
                total_cost=ctx.cost_ledger.total_cost,
                fig_digest="",
            )
        except Exception:
            pass

    def _milestone_self_audit(self, ctx: GenesisContext, phase: Phase, result: PhaseResult) -> None:
        """Run a self-audit at critical milestones (§6.10).

        Checks:
        - Budget consumption vs plan
        - Blocking issues accumulated
        - Test coverage expectations
        - Coherence of committed decisions
        """
        alerts: list[str] = []

        # Budget check
        if ctx.cost_ledger.total_cost > 0 and ctx.config.runtime.max_tokens > 0:
            tokens_used = ctx.cost_ledger.total_tokens_in + ctx.cost_ledger.total_tokens_out
            budget_pct = tokens_used / ctx.config.runtime.max_tokens
            if budget_pct > 0.8:
                alerts.append(f"Budget {budget_pct:.0%} consumed at phase {phase.id}")

        # Blocking issues check
        if ctx.mpd.blocking_issues and len(ctx.mpd.blocking_issues) > 3:
            alerts.append(f"{len(ctx.mpd.blocking_issues)} blocking issues accumulated")

        # Coherence check
        try:
            from bagel.genesis.coherence import CoherenceChecker
            checker = CoherenceChecker()
            score = checker.check(ctx.mpd)
            if score < 0.5:
                alerts.append(f"Coherence score low: {score:.2f}")
        except Exception:
            pass

        if alerts:
            ctx.mpd.add_blocking_issue(f"[self-audit:{phase.id}] " + "; ".join(alerts))
            self._mpd_save(ctx)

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
