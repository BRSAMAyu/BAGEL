"""Tests for bagel.genesis.redteam module."""
from __future__ import annotations

from bagel.genesis.redteam import (
    RedTeamAttack,
    RedTeamReport,
    RedTeamOracle,
)
from bagel.genesis.constitution import VisionConstitution


class TestRedTeamAttack:
    def test_creation_defaults(self):
        attack = RedTeamAttack(
            attack_id="RT-001",
            family="environment",
            attack="用户在地铁环境中打开应用",
        )
        assert attack.severity == "P2"
        assert attack.verdict == "PASS"
        assert attack.suggested_fix == []


class TestRedTeamReport:
    def test_all_passed_no_critical_failures(self):
        report = RedTeamReport(
            total_attacks=10,
            attacks=[
                RedTeamAttack(attack_id="RT-001", family="environment", attack="test", verdict="PASS", severity="P1"),
                RedTeamAttack(attack_id="RT-002", family="failure", attack="test", verdict="PASS", severity="P1"),
            ],
            critical_failures=[],
            revise_decisions=[],
        )
        assert report.all_passed is True

    def test_all_passed_with_critical_failure(self):
        report = RedTeamReport(
            total_attacks=10,
            attacks=[
                RedTeamAttack(attack_id="RT-001", family="failure", attack="test", verdict="BLOCK", severity="P1"),
            ],
            critical_failures=[
                RedTeamAttack(attack_id="RT-001", family="failure", attack="test", verdict="BLOCK", severity="P1"),
            ],
            revise_decisions=[],
        )
        assert report.all_passed is False

    def test_render_markdown(self):
        report = RedTeamReport(
            total_attacks=2,
            attacks=[
                RedTeamAttack(attack_id="RT-001", family="environment", attack="地铁场景", verdict="PASS", severity="P2"),
                RedTeamAttack(attack_id="RT-002", family="failure", attack="AI超时", verdict="REVISE", severity="P1"),
            ],
            critical_failures=[],
            revise_decisions=[
                RedTeamAttack(attack_id="RT-002", family="failure", attack="AI超时", verdict="REVISE", severity="P1", target_decision="test"),
            ],
        )
        md = report.render_markdown()
        assert "# Counterfactual Red-Team Report" in md
        assert "Total Attacks:" in md
        assert "Critical Failures (P1):" in md


class TestRedTeamOracle:
    def test_attack_families_defined(self):
        oracle = RedTeamOracle()
        assert "environment" in oracle.ATTACK_FAMILIES
        assert "persona" in oracle.ATTACK_FAMILIES
        assert "failure" in oracle.ATTACK_FAMILIES
        assert "philosophy" in oracle.ATTACK_FAMILIES
        assert len(oracle.ATTACK_FAMILIES["environment"]) == 5
        assert len(oracle.ATTACK_FAMILIES["failure"]) == 6

    def test_run_generates_report(self):
        from bagel.genesis.slice import ValueSlice

        oracle = RedTeamOracle()
        constitution = VisionConstitution(
            product_name="Test",
            north_star={"one_sentence": "Test product", "core_value": "低心理负担"},
            forbidden_directions=["surveillance"],
        )
        slices = [
            ValueSlice.model_validate({
                "id": "slice_1",
                "name": "Test Slice",
                "user_goal": "Test goal",
                "includes": ["feature_a"],
                "priority": 1,
                "status": "pending",
                "completed_items": [],
                "failed_items": [],
                "coding_task_ids": [],
                "completed_at": 0.0,
                "error_message": "",
            }),
        ]

        report = oracle.run(slices, constitution)
        assert isinstance(report, RedTeamReport)
        assert report.total_attacks == len(oracle.ATTACK_FAMILIES["environment"]) + len(oracle.ATTACK_FAMILIES["persona"]) + len(oracle.ATTACK_FAMILIES["failure"]) + len(oracle.ATTACK_FAMILIES["philosophy"])

    def test_run_targeted_specific_families(self):
        oracle = RedTeamOracle()
        constitution = VisionConstitution(
            product_name="Test",
            north_star={"one_sentence": "Test"},
            forbidden_directions=[],
        )

        report = oracle.run_targeted(constitution=constitution, attack_families=["environment"])
        assert report.total_attacks == len(oracle.ATTACK_FAMILIES["environment"])

    def test_severity_map(self):
        oracle = RedTeamOracle()
        assert oracle.SEVERITY_MAP["environment"] == "P2"
        assert oracle.SEVERITY_MAP["failure"] == "P1"
        assert oracle.SEVERITY_MAP["philosophy"] == "P3"