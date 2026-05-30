"""Tests for Stage 9: Genesis Long-Horizon — Task DAG, Anti-Drift, Milestones."""
from __future__ import annotations

from pathlib import Path

import pytest

from bagel.genesis.task_dag import TaskDAG, TaskNode
from bagel.genesis.anti_drift import AntiDriftProtocol, DriftReport, DriftSignal
from bagel.genesis.milestone import MilestoneVerifier, MilestoneCriterion, PHASE_MILESTONES


# ---------------------------------------------------------------------------
# Task DAG
# ---------------------------------------------------------------------------

class TestTaskDAG:
    def _make_dag(self) -> TaskDAG:
        dag = TaskDAG()
        dag.add_task(TaskNode(id="t1", phase_id="p1", name="task 1"))
        dag.add_task(TaskNode(id="t2", phase_id="p1", name="task 2", depends_on=["t1"]))
        dag.add_task(TaskNode(id="t3", phase_id="p1", name="task 3", depends_on=["t1"]))
        dag.add_task(TaskNode(id="t4", phase_id="p1", name="task 4", depends_on=["t2", "t3"]))
        return dag

    def test_add_task(self):
        dag = TaskDAG()
        dag.add_task(TaskNode(id="t1", phase_id="p", name="test"))
        assert "t1" in dag.tasks

    def test_add_dependency(self):
        dag = self._make_dag()
        assert "t1" in dag.tasks["t2"].depends_on

    def test_ready_tasks_initial(self):
        dag = self._make_dag()
        ready = dag.ready_tasks()
        assert len(ready) == 1
        assert ready[0].id == "t1"

    def test_ready_tasks_after_completion(self):
        dag = self._make_dag()
        dag.mark_completed("t1")
        ready = dag.ready_tasks()
        ready_ids = {t.id for t in ready}
        assert "t2" in ready_ids
        assert "t3" in ready_ids

    def test_ready_tasks_chain(self):
        dag = self._make_dag()
        dag.mark_completed("t1")
        dag.mark_completed("t2")
        dag.mark_completed("t3")
        ready = dag.ready_tasks()
        assert len(ready) == 1
        assert ready[0].id == "t4"

    def test_no_cycle_valid(self):
        dag = self._make_dag()
        assert not dag._has_cycle()

    def test_cycle_detected(self):
        dag = TaskDAG()
        dag.add_task(TaskNode(id="a", phase_id="p", name="a", depends_on=["b"]))
        dag.add_task(TaskNode(id="b", phase_id="p", name="b", depends_on=["a"]))
        assert dag._has_cycle()

    def test_validate_invariants_no_deps_on_nonexistent(self):
        dag = TaskDAG()
        dag.add_task(TaskNode(id="a", phase_id="p", name="a", depends_on=["nonexistent"]))
        violations = dag.validate_invariants()
        assert any("non-existent" in v for v in violations)

    def test_validate_invariants_clean(self):
        dag = self._make_dag()
        violations = dag.validate_invariants()
        assert len(violations) == 0

    def test_budget_annotations_are_allowed_without_limit(self):
        dag = TaskDAG()
        dag.add_task(TaskNode(id="a", phase_id="p", name="a", budget_tokens=1000))
        assert dag.validate_invariants() == []

    def test_budget_limit_blocks_oversized_pending_work(self):
        dag = TaskDAG(max_pending_budget_tokens=500)
        dag.add_task(TaskNode(id="a", phase_id="p", name="a", budget_tokens=800))
        violations = dag.validate_invariants()
        assert any("exceeds limit" in v for v in violations)

    def test_topological_order(self):
        dag = self._make_dag()
        order = dag.topological_order()
        assert order.index("t1") < order.index("t2")
        assert order.index("t1") < order.index("t3")
        assert order.index("t2") < order.index("t4")
        assert order.index("t3") < order.index("t4")

    def test_mark_failed(self):
        dag = self._make_dag()
        dag.mark_failed("t1")
        assert dag.tasks["t1"].status == "failed"

    def test_summary(self):
        dag = self._make_dag()
        dag.mark_completed("t1")
        summary = dag.summary()
        assert summary["completed"] == 1
        assert summary["pending"] == 3

    def test_from_phase_tasks(self):
        specs = [
            {"id": "a", "name": "Task A"},
            {"id": "b", "name": "Task B", "depends_on": ["a"]},
        ]
        dag = TaskDAG.from_phase_tasks("p1", specs)
        assert len(dag.tasks) == 2
        assert "a" in dag.tasks["b"].depends_on


# ---------------------------------------------------------------------------
# Anti-Drift Protocol
# ---------------------------------------------------------------------------

class TestAntiDrift:
    def test_no_drift(self):
        protocol = AntiDriftProtocol(
            constitution={"forbidden_directions": []},
            completion_horizon={"explicitly_excludes": []},
        )
        report = protocol.check_drift({
            "files_modified": ["src/app.py"],
            "decisions_made": ["use FastAPI"],
            "budget_used": 100,
            "budget_total": 1000,
        })
        assert not report.has_drift
        assert report.overall_score < 0.3

    def test_scope_drift(self):
        protocol = AntiDriftProtocol(
            constitution={},
            completion_horizon={"explicitly_excludes": ["legacy/"]},
        )
        report = protocol.check_drift({
            "files_modified": ["src/app.py", "legacy/old_module.py"],
            "decisions_made": [],
            "budget_used": 100,
            "budget_total": 1000,
        })
        assert report.has_drift
        assert any(s.category == "scope" for s in report.signals)

    def test_direction_drift(self):
        protocol = AntiDriftProtocol(
            constitution={"forbidden_directions": ["add blockchain"]},
        )
        report = protocol.check_drift({
            "files_modified": [],
            "decisions_made": ["add blockchain integration for audit trail"],
            "budget_used": 100,
            "budget_total": 1000,
        })
        assert report.has_drift
        assert any(s.category == "direction" and s.severity == "critical" for s in report.signals)

    def test_budget_drift(self):
        protocol = AntiDriftProtocol(
            constitution={},
            completion_horizon={},
        )
        report = protocol.check_drift({
            "files_modified": [],
            "decisions_made": [],
            "budget_used": 800,
            "budget_total": 1000,
            "phase": "vision_intake",
        })
        assert any(s.category == "budget" for s in report.signals)

    def test_tempo_drift(self):
        protocol = AntiDriftProtocol(
            constitution={"max_hours": 4},
        )
        report = protocol.check_drift({
            "files_modified": [],
            "decisions_made": [],
            "budget_used": 100,
            "budget_total": 1000,
            "elapsed_hours": 5.0,
        })
        assert any(s.category == "tempo" for s in report.signals)

    def test_drift_trend(self):
        protocol = AntiDriftProtocol()
        protocol.check_drift({"files_modified": [], "decisions_made": [], "budget_used": 0, "budget_total": 1})
        protocol.check_drift({"files_modified": [], "decisions_made": [], "budget_used": 0, "budget_total": 1})
        trend = protocol.drift_trend()
        assert len(trend) == 2

    def test_enforce_halts_and_alerts_on_drift(self):
        protocol = AntiDriftProtocol()
        report = DriftReport(
            signals=[
                DriftSignal(
                    category="scope",
                    severity="critical",
                    description="modified excluded file",
                    evidence="x",
                    correction="rollback",
                )
            ],
            overall_score=0.8,
        )
        alerts = []

        result = protocol.enforce(report, on_alert=lambda alert, _report: alerts.append(alert))

        assert result.halted is True
        assert result.rolled_back is False
        assert alerts and "drift score" in alerts[0]

    def test_critical_signals(self):
        protocol = AntiDriftProtocol(
            constitution={"forbidden_directions": ["bad direction"]},
        )
        report = protocol.check_drift({
            "files_modified": [],
            "decisions_made": ["proceed with bad direction choice"],
            "budget_used": 0,
            "budget_total": 1,
        })
        assert len(report.critical_signals) > 0


# ---------------------------------------------------------------------------
# Milestone Verification
# ---------------------------------------------------------------------------

class TestMilestones:
    def test_file_exists_criterion(self, tmp_path):
        (tmp_path / ".bagel").mkdir()
        (tmp_path / ".bagel" / "vision.md").write_text("Vision doc")
        verifier = MilestoneVerifier(workspace=tmp_path)
        result = verifier.verify_phase("vision_intake")
        assert result.passed

    def test_file_not_found(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        result = verifier.verify_phase("vision_intake")
        assert not result.passed

    def test_constitution_custom_validator(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        (tmp_path / ".bagel").mkdir()
        (tmp_path / ".bagel" / "constitution.json").write_text("{}")
        result = verifier.verify_phase("constitution", {"constitution_valid": True})
        assert result.passed

    def test_no_drift_criterion(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        result = verifier.verify_phase("release", {"drift_report": None})
        assert result.passed

    def test_drift_blocks_release(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        mock_drift = DriftReport(
            signals=[DriftSignal("scope", "high", "test", "test", "test")],
            overall_score=0.8,
        )
        result = verifier.verify_phase("release", {"drift_report": mock_drift})
        assert not result.passed

    def test_register_custom_validator(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        verifier.register_validator("app_boot", lambda ctx: True)
        result = verifier.verify_phase("skeleton", {"app_boots": True, "all_routes_stubbed": False})
        # app_boot passes via registered validator, routes fails via default
        criteria = {r["criterion_id"]: r["passed"] for r in result.criteria_results}
        assert criteria.get("app_boots") is True

    def test_list_milestones(self):
        milestones = MilestoneVerifier().list_milestones("vision_intake")
        assert len(milestones) >= 1
        all_m = MilestoneVerifier().list_milestones()
        assert len(all_m) >= 5

    def test_unknown_phase(self, tmp_path):
        verifier = MilestoneVerifier(workspace=tmp_path)
        result = verifier.verify_phase("nonexistent_phase")
        assert result.passed  # No criteria = auto-pass

    def test_phase_milestones_defined(self):
        expected_phases = {"vision_intake", "constitution", "skeleton", "value_slices", "release"}
        assert expected_phases.issubset(set(PHASE_MILESTONES.keys()))
