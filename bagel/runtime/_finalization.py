from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from bagel.config.loader import BagelConfig
    from bagel.event_store.sqlite_store import SQLiteEventStore
    from bagel.graph.fig_store import FIGStore
    from bagel.schemas.task import CodingTask
    from bagel.repo.workspace import Workspace

from bagel.evaluation.patch_quality import analyze_patch_quality
from bagel.reporting.diagnostics import build_debug_checklist, build_diagnostics_summary
from bagel.schemas.base import EventType, sha256_text
from bagel.schemas.feedback import FeedbackNode as _FB
from bagel.schemas.task import TaskResult
from pydantic import TypeAdapter

_fb_adapter = TypeAdapter(_FB)


class FinalizationMixin:
    def _finalize(self, success: bool, run_id: str, task: CodingTask, workspace: Workspace, fig: FIGStore, store: SQLiteEventStore, metrics: dict[str, Any], started: float) -> TaskResult:
        metrics["wall_clock_time"] = time.time() - started
        metrics["final_success_rate"] = 1.0 if success else 0.0
        metrics["cost_to_success"] = metrics["tool_call_count"] if success else None

        # Compute improved wasted_retry_ratio
        total_retries = metrics.get("total_retries", 0)
        wasted_retries = metrics.get("wasted_retries", 0)
        if total_retries > 0:
            metrics["wasted_retry_ratio"] = wasted_retries / total_retries
        else:
            iterations = metrics.get("iterations", 0)
            metrics["wasted_retry_ratio"] = max(0, iterations - (1 if success else 0)) / max(1, iterations)

        # 1. Compute regression rate and condense stable frontier upfront
        if success:
            metrics["regression_breakage_rate"] = 0.0
            condensed = fig.condense_stable_frontier(max_nodes=32)
            if condensed:
                metrics["condensed_nodes"] = len(condensed.source_nodes)
                self._event(store, run_id, task.task_id, fig, EventType.CondensedSubgraphCreated, condensed.model_dump(mode="json"), actor="graph")
        else:
            feedbacks = []
            for _, data in fig.graph.nodes(data=True):
                if data.get("node_type") == "feedback":
                    try:
                        feedbacks.append(_fb_adapter.validate_python(data["payload"]))
                    except Exception:
                        pass
            feedbacks = sorted(feedbacks, key=lambda f: f.feedback_id)

            had_pass = False
            regressions = 0
            total_after_pass = 0
            for fb in feedbacks:
                if fb.result == "passed":
                    had_pass = True
                elif fb.result == "failed" and had_pass:
                    regressions += 1
                if had_pass:
                    total_after_pass += 1
            metrics["regression_breakage_rate"] = regressions / max(1, total_after_pass) if had_pass else 0.0

        # 2. Extract final patch upfront
        final_patch = ""
        patch_path = workspace.run_dir / "final.patch"
        try:
            final_patch = self.workspace_manager.export_patch(workspace.root, patch_path, base_ref=workspace.initial_commit)
        except Exception:
            pass

        # 3. Rigorous multi-level patch correctness validation
        patch_applies = metrics.get("patch_applies_cleanly", False)
        target_tests_pass = metrics.get("patch_target_tests_pass", False)
        no_forbidden = metrics.get("patch_no_forbidden_files", True)
        regression_breakage = metrics.get("regression_breakage_rate", 0.0) > 0.0
        quality = analyze_patch_quality(
            final_patch,
            allowed_files=list(task.target_files or []),
            max_lines_changed=int((task.evaluation_spec or {}).get("max_lines_changed", 40)),
        )
        metrics["patch_changed_files"] = quality.changed_files
        metrics["patch_changed_lines"] = quality.changed_lines
        metrics["patch_syntax_only"] = quality.syntax_only
        metrics["patch_import_only"] = quality.import_only
        metrics["patch_doc_or_comment_only"] = quality.doc_or_comment_only
        metrics["patch_minimality_score"] = quality.minimality_score
        metrics["patch_forbidden_files"] = quality.forbidden_files
        if quality.forbidden_files:
            no_forbidden = False
            metrics["patch_no_forbidden_files"] = False

        semantic_guard_pass = True
        semantic_command = (task.evaluation_spec or {}).get("semantic_validation_command")
        if semantic_command and final_patch.strip():
            semantic_feedback = self.sandbox.run_tests(
                str(semantic_command),
                workspace.root,
                workspace.sandbox_logs_dir,
                timeout=self.config.probe.timeout_seconds,
            )
            semantic_guard_pass = semantic_feedback.result == "passed"
        metrics["patch_semantic_guard_pass"] = semantic_guard_pass

        if not final_patch or not final_patch.strip():
            # empty patch is false
            metrics["patch_correctness"] = False
        elif regression_breakage:
            # hidden regression is false
            metrics["patch_correctness"] = False
        elif quality.syntax_only and (not success or not target_tests_pass):
            # syntax-only false if tests fail
            metrics["patch_correctness"] = False
        elif not semantic_guard_pass:
            metrics["patch_correctness"] = False
        elif quality.minimality_score < 0.2:
            metrics["patch_correctness"] = False
        else:
            # passing patch is correct only when the guard chain remains clean.
            if success and no_forbidden:
                metrics["patch_correctness"] = True
                metrics["patch_applies_cleanly"] = True
                metrics["patch_target_tests_pass"] = True
            elif patch_applies and target_tests_pass and no_forbidden:
                metrics["patch_correctness"] = True
            else:
                metrics["patch_correctness"] = False

        # Model capability suspected detection
        iterations = metrics.get("iterations", 0)
        max_iterations = self.config.runtime.max_iterations
        wasted_ratio = metrics["wasted_retry_ratio"]
        valid_probe_rate = metrics.get("valid_probe_rate", 0.0)
        if (
            not success
            and iterations >= max_iterations * 0.8
            and wasted_ratio > 0.8
            and valid_probe_rate > 0.5
        ):
            metrics["model_capability_suspected"] = True
            metrics["exit_reason"] = "model_capability_insufficient_final"
        else:
            metrics["model_capability_suspected"] = False
            metrics.setdefault("exit_reason", "success" if success else "failure")

        # Compute omitted belief precision/recall
        ob_metrics = self._compute_omitted_belief_metrics(fig, success)
        metrics["omitted_belief_precision"] = ob_metrics["omitted_belief_precision"]
        metrics["omitted_belief_recall"] = ob_metrics["omitted_belief_recall"]
        graph_query_started = time.perf_counter()
        active_beliefs = fig.active_beliefs()
        active_actions = fig.actions()
        for belief_item in active_beliefs[:5]:
            fig.downstream_actions(belief_item.belief_id)
        metrics["graph_query_latency"] = time.perf_counter() - graph_query_started
        metrics["active_node_count"] = fig.graph.number_of_nodes()
        metrics["frontier_size"] = len(active_beliefs) + len(active_actions)
        metrics["fig_overhead_ratio"] = metrics["active_node_count"] / max(1, metrics.get("tool_call_count", 0))
        metrics["gamma_fig"] = self.lazy_tier_metrics.gamma_fig_estimate(metrics.get("tool_call_count", 1))
        metrics["lazy_tier_activations"] = self.lazy_tier_metrics.to_dict()
        metrics["routing_log"] = self.model_router.log.to_json()
        metrics.update(self._compute_attribution_success_metrics(task, fig, store, run_id))

        try:
            metrics_path = workspace.run_dir / "metrics.json"
            metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
        except Exception:
            pass

        try:
            self._event(store, run_id, task.task_id, fig, EventType.TaskSucceeded if success else EventType.TaskFailed, {"success": success, "metrics": metrics}, actor="runtime")
        except Exception:
            pass

        report_path = workspace.run_dir / "report.md"
        try:
            report_path = self._write_report(success, task, run_id, workspace, store, fig, metrics, final_patch)
            self._event(store, run_id, task.task_id, fig, EventType.FinalReportGenerated, {"path": str(report_path)}, actor="runtime")
        except Exception:
            pass

        return TaskResult(run_id=run_id, task_id=task.task_id, success=success, final_patch=final_patch, metrics=metrics, report_path=str(report_path), events_path=str(workspace.run_dir / "events.sqlite"))

    def _write_report(self, success: bool, task: CodingTask, run_id: str, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, metrics: dict[str, Any], final_patch: str) -> Path:
        events = store.list_events(run_id)
        report = workspace.run_dir / "final_report.md"
        diagnostics = build_diagnostics_summary(fig, events)
        checklist = build_debug_checklist(events)
        causal_summary = self._causal_diagnostics_text(success, diagnostics)
        completeness = store.validate_run_completeness(run_id)

        sections: list[str] = []

        # 1. Task summary
        sections.append(f"# BAGEL Run Report: {run_id}\n")
        sections.append("## Task Summary\n")
        sections.append(f"- run_id: `{run_id}`")
        sections.append(f"- task_id: `{task.task_id}`")
        sections.append(f"- name: {task.name}")
        sections.append(f"- result: {'SUCCESS' if success else 'FAILURE'}")
        sections.append(f"- duration: {metrics.get('wall_clock_time', 0):.2f}s")
        sections.append(f"- iterations: {metrics.get('iterations', 1)}")

        # 2. Patch diff
        sections.append("\n## Patch Diff\n")
        sections.append("```diff")
        sections.append(final_patch)
        sections.append("```")

        # 3. Belief timeline
        sections.append("\n## Belief Timeline\n")
        belief_events = [e for e in events if "Belief" in e.event_type]
        for e in belief_events:
            payload = e.payload
            belief_data = payload.get("belief", payload)
            belief_id = belief_data.get("belief_id", "?")
            claim = belief_data.get("claim", "")
            state = belief_data.get("lifecycle_state", "")
            sections.append(f"- [{e.event_type}] `{belief_id}` ({state}): {claim[:80]}")

        # 4. Failure timeline
        sections.append("\n## Failure Timeline\n")
        failure_events = [e for e in events if e.event_type in ("FeedbackReceived", "TaskFailed")]
        for e in failure_events:
            feedback_id = e.payload.get("feedback_id", "")
            result = e.payload.get("result", "")
            summary = e.payload.get("observed_summary", "")
            sections.append(f"- [{e.event_type}] `{feedback_id}`: result={result}, {summary[:80]}")

        # 5. Evidence matrix
        sections.append("\n## Evidence Matrix\n")
        matrix_events = [e for e in events if e.event_type == "EvidenceMatrixBuilt"]
        for e in matrix_events:
            matrix_id = e.payload.get("matrix_id", "")
            sections.append(f"- Matrix `{matrix_id}` built at graph v{e.graph_version}")

        # 6. Probe results
        sections.append("\n## Probe Results\n")
        probe_events = [e for e in events if "Probe" in e.event_type]
        for e in probe_events:
            probe_id = e.payload.get("probe_id", "")
            sections.append(f"- [{e.event_type}] `{probe_id}`")

        # 7. Arbiter decisions
        sections.append("\n## Arbiter Decisions\n")
        arbiter_events = [e for e in events if e.event_type == "ArbiterDecisionMade"]
        for e in arbiter_events:
            decision = e.payload.get("decision", "")
            entropy = e.payload.get("entropy", 0)
            targets = e.payload.get("target_beliefs", [])
            sections.append(f"- decision={decision}, entropy={entropy:.3f}, targets={targets}")

        # 8. Safe revision
        sections.append("\n## Safe Revision\n")
        revision_events = [e for e in events if "SafeRevision" in e.event_type or e.event_type == "SafeRevisionChecked"]
        for e in revision_events:
            is_safe = e.payload.get("is_safe", "")
            stale = e.payload.get("stale_actions", [])
            sections.append(f"- [{e.event_type}] is_safe={is_safe}, stale_actions={stale}")

        # 9. Causal diagnostics
        sections.append("\n## Causal Diagnostics\n")
        sections.append(causal_summary)

        # 10. Debug checklist
        sections.append("\n## Debug Checklist\n")
        sections.append("```json")
        sections.append(json.dumps(checklist, indent=2, sort_keys=True))
        sections.append("```")

        # 11. Event counts (from diagnostics)
        sections.append("\n## Event Counts\n")
        for etype, count in sorted(diagnostics.get("event_counts", {}).items()):
            sections.append(f"- {etype}: {count}")

        # 12. Active beliefs
        sections.append("\n## Active Beliefs\n")
        active = fig.active_beliefs()
        sections.append(f"Total active: {len(active)}")
        for b in active:
            sections.append(f"- `{b.belief_id}`: {b.claim[:60]} (state: {b.lifecycle_state})")

        # 13. Diagnostic state
        sections.append("\n## Diagnostic State\n")
        sections.append("```json")
        sections.append(json.dumps(diagnostics, indent=2, sort_keys=True))
        sections.append("```")

        # 14. Run completeness
        sections.append("\n## Run Completeness\n")
        sections.append(f"- complete: {completeness['is_complete']}")
        if completeness["missing_events"]:
            sections.append(f"- missing: {completeness['missing_events']}")

        # 15. Cost metrics
        sections.append("\n## Cost Metrics\n")
        sections.append(f"- tool calls: {metrics.get('tool_call_count', 0)}")
        sections.append(f"- tokens: {metrics.get('token_cost', 0)}")
        sections.append(f"- cost_usd: ${metrics.get('model_cost_usd', 0.0):.4f}")
        sections.append(f"- first_pass_success: {metrics.get('first_pass_success_rate', 0.0)}")
        sections.append(f"- final_success_rate: {metrics.get('final_success_rate', 0.0)}")
        sections.append(f"- recovery_after_first_failure: {metrics.get('recovery_after_first_failure', False)}")
        sections.append(f"- cost_to_success: {metrics.get('cost_to_success')}")
        sections.append(f"- wasted_retry_ratio: {metrics.get('wasted_retry_ratio', 0.0)}")
        sections.append("```json")
        sections.append(json.dumps(metrics, indent=2, sort_keys=True))
        sections.append("```")

        # 16. Reproducibility
        sections.append("\n## Reproducibility\n")
        sections.append(f"- events: `{workspace.run_dir / 'events.sqlite'}`")
        sections.append(f"- workspace initial commit: `{workspace.initial_commit}`")
        sections.append(f"- task hash: `{sha256_text(task.model_dump_json())}`")
        sections.append(f"- graph versions: {fig.version}")

        report.write_text("\n".join(sections) + "\n", encoding="utf-8")
        (workspace.run_dir / "report.md").write_text(report.read_text(encoding="utf-8"), encoding="utf-8")
        return report

    def _write_reproducibility_inputs(self, workspace: Workspace, task: CodingTask) -> None:
        (workspace.run_dir / "prompts").mkdir(exist_ok=True)
        (workspace.run_dir / "model_outputs").mkdir(exist_ok=True)
        (workspace.run_dir / "config.yaml").write_text(yaml.safe_dump(self.config.model_dump(mode="json"), sort_keys=True), encoding="utf-8")
        snapshot_lines = []
        for path in sorted(workspace.root.rglob("*")):
            if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                snapshot_lines.append(str(path.relative_to(workspace.root)))
        (workspace.run_dir / "repo_snapshot.txt").write_text("\n".join(snapshot_lines) + "\n", encoding="utf-8")
        (workspace.run_dir / "task.json").write_text(task.model_dump_json(indent=2), encoding="utf-8")

    def _causal_diagnostics_text(self, success: bool, diagnostics: dict[str, Any]) -> str:
        decision = diagnostics.get("latest_arbiter_decision") or {}
        top = decision.get("ranked_beliefs", [{}])[0] if decision.get("ranked_beliefs") else {}
        if success:
            return (
                "The run produced a passing patch. The trace records the belief lineage, probe signals, "
                f"and arbiter target `{top.get('belief_id', 'n/a')}` for post-hoc inspection."
            )
        return (
            "The run did not produce a passing patch. BAGEL is degrading gracefully by preserving a causal "
            "diagnostic trace: inspect challenged/stale beliefs, probe rejection reasons, and the latest "
            f"arbiter target `{top.get('belief_id', 'n/a')}` before manual handoff."
        )

    def _event(self, store: SQLiteEventStore, run_id: str, task_id: str, fig: FIGStore, event_type: str, payload: dict[str, Any] | Any, actor: str | None = None) -> None:
        if hasattr(payload, "model_dump"):
            payload = payload.model_dump(mode="json")
        elif not isinstance(payload, dict):
            payload = {"value": payload}
        store.append_event(run_id, task_id, fig.version, event_type, payload, actor=actor)
        if self.event_callback is not None:
            try:
                self.event_callback(event_type, dict(payload), actor)
            except Exception:
                # Progress streaming must never perturb the repair loop.
                pass
        
        # Push to async queue if active
        if hasattr(self, "_async_event_queue") and self._async_event_queue is not None:
            try:
                import asyncio
                from bagel.runtime import events as ev_mod
                ev_class = getattr(ev_mod, event_type, None)
                if ev_class is not None:
                    sig = ev_class.model_fields if hasattr(ev_class, "model_fields") else {}
                    filtered_payload = {k: v for k, v in payload.items() if k in sig}
                    
                    # Ensure mandatory fields are present
                    for field_name, field_info in sig.items():
                        if field_info.is_required() and field_name not in filtered_payload:
                            if field_info.annotation is str:
                                filtered_payload[field_name] = ""
                            elif field_info.annotation in (int, float):
                                filtered_payload[field_name] = 0
                                
                    event_obj = ev_class(**filtered_payload)
                    try:
                        loop = asyncio.get_running_loop()
                        loop.call_soon_threadsafe(self._async_event_queue.put_nowait, event_obj)
                    except RuntimeError:
                        loop = asyncio.get_event_loop()
                        loop.call_soon_threadsafe(self._async_event_queue.put_nowait, event_obj)
            except Exception:
                pass
