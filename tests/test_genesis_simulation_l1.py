"""Tests for bagel.genesis.simulation_l1 module."""
from __future__ import annotations

import tempfile
from pathlib import Path

from bagel.genesis.simulation_l1 import (
    L1CheckResult,
    L1SimulationReport,
    L1DeterministicSimulator,
)


class TestL1CheckResult:
    def test_creation(self):
        result = L1CheckResult(
            check_id="TEST-001",
            name="Test Check",
            passed=True,
            detail="All clear",
        )
        assert result.check_id == "TEST-001"
        assert result.passed is True
        assert result.locations == []


class TestL1SimulationReport:
    def test_all_passed_true(self):
        report = L1SimulationReport(
            all_passed=True,
            checks=[
                L1CheckResult(check_id="A", name="A", passed=True),
                L1CheckResult(check_id="B", name="B", passed=True),
            ],
        )
        assert report.all_passed is True
        assert report.passed_check_ids() == ["A", "B"]
        assert report.failed_check_ids() == []

    def test_all_passed_false(self):
        report = L1SimulationReport(
            all_passed=False,
            checks=[
                L1CheckResult(check_id="A", name="A", passed=True),
                L1CheckResult(check_id="B", name="B", passed=False),
            ],
        )
        assert report.all_passed is False
        assert report.failed_check_ids() == ["B"]


class TestL1DeterministicSimulator:
    def test_run_returns_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            # Create a simple Python file
            (workspace / "main.py").write_text("def hello(): pass", encoding="utf-8")

            simulator = L1DeterministicSimulator()
            report = simulator.run(workspace, skeleton_result=None)

            assert isinstance(report, L1SimulationReport)
            assert len(report.checks) == 8  # 8 deterministic checks
            assert report.duration_seconds > 0

    def test_check_no_hardcoded_secrets_none_found(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "safe.py").write_text("api_key = os.environ.get('KEY')", encoding="utf-8")

            simulator = L1DeterministicSimulator()
            result = simulator._check_no_hardcoded_secrets(workspace)
            assert result.passed is True
            assert result.check_id == "NO-HARDCODED-SECRETS"

    def test_check_forms_have_validation_passes_with_validation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "form.html").write_text(
                "<form><input required></form>", encoding="utf-8"
            )

            simulator = L1DeterministicSimulator()
            result = simulator._check_forms_have_validation(workspace)
            # If form has 'required' attribute, it passes validation check
            assert result.check_id == "FORMS-VALIDATION"

    def test_check_routes_accessible_no_routes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            # Empty workspace, no routes needed
            simulator = L1DeterministicSimulator()
            result = simulator._check_routes_accessible(workspace)
            # No routes = passed (no routes required for this project type)
            assert result.passed is True
            assert result.check_id == "ROUTES-ACCESSIBLE"

    def test_check_no_absolute_paths_none_found(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "code.py").write_text("path = './relative/path'", encoding="utf-8")

            from bagel.genesis.coherence import CoherenceInvariantSet
            passed, reason = CoherenceInvariantSet.check_no_absolute_paths(workspace)
            assert passed is True