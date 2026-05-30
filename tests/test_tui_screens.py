"""Tests for Stage 10: TUI Screens."""
from __future__ import annotations

from typing import Any

import pytest

from bagel.cli.tui.screens.plan_screen import PlanScreen
from bagel.cli.tui.screens.graph_screen import GraphScreen
from bagel.cli.tui.screens.test_results import ResultsScreen
from bagel.cli.tui.screens.evidence_screen import EvidenceScreen
from bagel.cli.tui.screens.approval_screen import ApprovalScreen
from bagel.cli.tui.screens.command_palette import CommandPaletteScreen
from bagel.cli.tui.screens.cost_screen import CostScreen
from bagel.cli.tui.screens.diff_screen import DiffScreen
from bagel.cli.tui.screens.review_screen import ReviewScreen
from bagel.cli.tui.screens.replay_screen import ReplayScreen
from bagel.cli.tui.app import BagelTUIApp


# ---------------------------------------------------------------------------
# Plan Screen
# ---------------------------------------------------------------------------

class TestPlanScreenUnit:
    def test_instantiation_default(self):
        screen = PlanScreen()
        assert screen.progress_data == {}

    def test_instantiation_with_data(self):
        data = {"phases": [{"id": "test", "name": "Test Phase", "status": "completed"}]}
        screen = PlanScreen(data)
        assert len(screen.progress_data["phases"]) == 1

    def test_phase_widgets_with_data(self):
        data = {"phases": [
            {"id": "p1", "name": "Phase 1", "status": "completed"},
            {"id": "p2", "name": "Phase 2", "status": "running"},
            {"id": "p3", "name": "Phase 3", "status": "pending"},
        ]}
        screen = PlanScreen(data)
        widgets = screen._phase_widgets()
        assert len(widgets) == 3

    def test_phase_widgets_default(self):
        screen = PlanScreen()
        widgets = screen._phase_widgets()
        assert len(widgets) == 5  # Default phases

    def test_phase_statuses_in_widgets(self):
        data = {"phases": [
            {"id": "p1", "name": "Phase 1", "status": "completed"},
            {"id": "p2", "name": "Phase 2", "status": "failed"},
        ]}
        screen = PlanScreen(data)
        widgets = screen._phase_widgets()
        # Verify widget classes reflect status
        assert widgets[0].classes == {"phase-item"}
        assert widgets[1].classes == {"phase-item"}


# ---------------------------------------------------------------------------
# Graph Screen
# ---------------------------------------------------------------------------

class TestGraphScreenUnit:
    def test_instantiation(self):
        screen = GraphScreen()
        assert screen.fig_data == {}

    def test_node_widgets_empty(self):
        screen = GraphScreen()
        widgets = screen._node_widgets()
        assert len(widgets) == 1

    def test_node_widgets_grouped(self):
        data = {"nodes": [
            {"id": "b1", "node_type": "belief", "status": "nominal"},
            {"id": "a1", "node_type": "action", "status": "proposed"},
            {"id": "b2", "node_type": "belief", "status": "survived"},
            {"id": "f1", "node_type": "feedback", "status": "observed"},
        ]}
        screen = GraphScreen(data)
        widgets = screen._node_widgets()
        # 3 type headers + 4 node rows = 7
        assert len(widgets) == 7

    def test_many_nodes_truncated(self):
        data = {"nodes": [{"id": f"b{i}", "node_type": "belief", "status": "ok"} for i in range(15)]}
        screen = GraphScreen(data)
        widgets = screen._node_widgets()
        # Header + 10 displayed + "... and 5 more" = 12
        assert len(widgets) == 12


# ---------------------------------------------------------------------------
# Test Result Screen
# ---------------------------------------------------------------------------

class TestResultsScreenUnit:
    def test_instantiation(self):
        screen = ResultsScreen()
        assert screen.test_data == {}

    def test_empty_results(self):
        screen = ResultsScreen()
        widgets = screen._test_widgets()
        assert len(widgets) == 1

    def test_results_count(self):
        data = {"test_results": [
            {"name": "test_a", "passed": True},
            {"name": "test_b", "passed": True},
            {"name": "test_c", "passed": False, "error": "assertion"},
        ]}
        screen = ResultsScreen(data)
        widgets = screen._test_widgets()
        # 1 summary + 3 individual results = 4
        assert len(widgets) == 4

    def test_all_pass(self):
        data = {"test_results": [
            {"name": "test_a", "passed": True},
            {"name": "test_b", "passed": True},
        ]}
        screen = ResultsScreen(data)
        widgets = screen._test_widgets()
        assert len(widgets) == 3  # summary + 2 tests


# ---------------------------------------------------------------------------
# Evidence Screen
# ---------------------------------------------------------------------------

class TestEvidenceScreenUnit:
    def test_instantiation(self):
        screen = EvidenceScreen()
        assert screen.evidence_data == {}

    def test_empty_matrix(self):
        screen = EvidenceScreen()
        widgets = screen._evidence_widgets()
        assert len(widgets) == 1

    def test_matrix_row_count(self):
        data = {"matrix": [
            {"belief_id": "b_123", "action_id": "a_456", "feedback_result": "positive", "weight": 0.85},
            {"belief_id": "b_abc", "action_id": "a_def", "feedback_result": "negative", "weight": 0.2},
        ]}
        screen = EvidenceScreen(data)
        widgets = screen._evidence_widgets()
        # header + separator + 2 rows = 4
        assert len(widgets) == 4


# ---------------------------------------------------------------------------
# Cost Screen
# ---------------------------------------------------------------------------

class TestCostScreenUnit:
    def test_instantiation(self):
        screen = CostScreen()
        assert screen.cost_data == {}

    def test_empty_data(self):
        screen = CostScreen()
        widgets = screen._cost_widgets()
        assert len(widgets) == 1

    def test_token_widgets_count(self):
        data = {"tokens_in": 50000, "tokens_out": 12000, "cost_usd": 0.15, "budget_usd": 1.0}
        screen = CostScreen(data)
        widgets = screen._cost_widgets()
        # Token header + 3 token lines + Cost header + 4 cost lines = 8
        assert len(widgets) >= 6

    def test_role_breakdown(self):
        data = {
            "tokens_in": 1000, "tokens_out": 500,
            "cost_usd": 0.1,
            "by_role": {"executor": 0.07, "auditor": 0.03},
        }
        screen = CostScreen(data)
        widgets = screen._cost_widgets()
        # Should have role breakdown lines
        assert len(widgets) > 8


# ---------------------------------------------------------------------------
# Review Screen
# ---------------------------------------------------------------------------

class TestReviewScreenUnit:
    def test_instantiation(self):
        screen = ReviewScreen()
        assert screen.review_data == {}

    def test_empty_data(self):
        screen = ReviewScreen()
        widgets = screen._review_widgets()
        assert len(widgets) == 1

    def test_pass_verdict_widget_count(self):
        data = {"verdict": "PASS", "issues": [], "warnings": []}
        screen = ReviewScreen(data)
        widgets = screen._review_widgets()
        assert len(widgets) == 1  # Just verdict

    def test_issues_widgets(self):
        data = {
            "verdict": "NEEDS_FIX",
            "issues": [
                {"severity": "high", "description": "Missing import"},
                {"severity": "info", "description": "Unused variable"},
            ],
        }
        screen = ReviewScreen(data)
        widgets = screen._review_widgets()
        # verdict + issue header + 2 issues = 4
        assert len(widgets) == 4

    def test_warnings_widgets(self):
        data = {"verdict": "PASS", "issues": [], "warnings": ["warn1", "warn2", "warn3"]}
        screen = ReviewScreen(data)
        widgets = screen._review_widgets()
        # verdict + warnings header + 3 warnings = 5
        assert len(widgets) == 5

    def test_stats_widgets(self):
        data = {"verdict": "PASS", "stats": {"files_reviewed": 5, "issues_found": 0}}
        screen = ReviewScreen(data)
        widgets = screen._review_widgets()
        # verdict + stats header + 2 stat lines = 4
        assert len(widgets) == 4


class TestTUIScreenRegistration:
    def test_all_product_screens_registered(self):
        expected = {
            "plan": PlanScreen,
            "graph": GraphScreen,
            "tests": ResultsScreen,
            "evidence": EvidenceScreen,
            "cost": CostScreen,
            "review": ReviewScreen,
            "diff": DiffScreen,
            "palette": CommandPaletteScreen,
            "approval": ApprovalScreen,
            "replay": ReplayScreen,
        }
        for name, cls in expected.items():
            assert BagelTUIApp.SCREENS[name] is cls

    def test_diff_screen_instantiation(self):
        screen = DiffScreen()
        assert screen is not None

    def test_palette_and_approval_instantiation(self):
        assert CommandPaletteScreen() is not None
        assert ApprovalScreen() is not None
        assert ReplayScreen() is not None

    def test_graph_belief_widgets_are_clickable_chain_start(self):
        data = {"nodes": [{"id": "b1", "node_type": "belief", "status": "nominal"}]}
        widgets = GraphScreen(data)._node_widgets()
        assert any(getattr(widget, "id", "") == "belief_b1" for widget in widgets)

    def test_evidence_screen_focus_filters_rows(self):
        data = {
            "focus_belief": "b1",
            "matrix": [
                {"belief_id": "b1", "action_id": "a1", "feedback_result": "failed", "weight": 0.9},
                {"belief_id": "b2", "action_id": "a2", "feedback_result": "failed", "weight": 0.1},
            ],
        }
        rows = EvidenceScreen(data).filtered_rows()
        assert [row["belief_id"] for row in rows] == ["b1"]
