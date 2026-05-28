"""Tests for P6: Genesis runtime closure."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from bagel.genesis.mission import GenesisMission, PhaseResult, PhaseStatus
from bagel.genesis.runtime import GenesisRuntime
from bagel.genesis.simulation_l2 import L2ScenarioGenerator
from bagel.genesis.slice import ValueSlice
from bagel.genesis.redteam import RedTeamAttack, RedTeamOracle


class TestSentinelFixExecution:
    def test_execute_fix_generates_real_tasks(self):
        """_execute_fix should delegate to BagelRuntime with triaged findings."""
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            # Set up triage report
            triage_dir = ws / ".bagel" / "triage"
            triage_dir.mkdir(parents=True)
            triage_data = {
                "findings": [
                    {"file": "main.py", "category": "security", "severity": "critical",
                     "description": "Hardcoded secret"},
                ],
                "by_severity": {"critical": 1},
            }
            (triage_dir / "triage_report.json").write_text(
                json.dumps(triage_data), encoding="utf-8"
            )

            # GenesisRuntime._execute_fix should create tasks per file
            from bagel.genesis.mission import Phase
            from bagel.genesis.runtime import GenesisContext
            runtime = GenesisRuntime()
            ctx = GenesisContext(
                workspace=ws,
                run_dir=ws / ".bagel",
                mission=GenesisMission(),
            )
            phase = Phase(id="fix", name="Fix Generation")
            result = runtime._execute_fix(phase, ctx)

            assert result.phase_id == "fix"
            # Should have attempted fixes
            assert len(result.completed_items) > 0 or len(result.failed_items) > 0


class TestSentinelVerifyGating:
    def test_execute_verify_fails_on_test_failure(self):
        """_execute_verify must return success=False when tests fail."""
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            # Create a failing test
            (ws / "test_fail.py").write_text(
                "def test_always_fails():\n    assert False\n",
                encoding="utf-8",
            )

            from bagel.genesis.mission import Phase
            from bagel.genesis.runtime import GenesisContext
            runtime = GenesisRuntime()
            ctx = GenesisContext(
                workspace=ws,
                run_dir=ws / ".bagel",
                mission=GenesisMission(),
            )
            phase = Phase(id="verify", name="Verification")
            result = runtime._execute_verify(phase, ctx)

            # Should fail because the test fails
            assert not result.success


class TestSliceGrouping:
    def test_value_slice_uses_grouped_task(self):
        """Value slice execution should create one CodingTask per subtask, not per file."""
        # Verify by checking the code structure — the inner function _execute_task
        # should create ONE CT for all files in the task, not loop over files
        import inspect
        from bagel.genesis.runtime import GenesisRuntime

        source = inspect.getsource(GenesisRuntime._execute_value_slices)
        # The old anti-pattern was "for f in task_files:" creating CT per file
        # The new pattern creates one CT with all files
        assert "for f in task_files:" not in source
        assert "file_list = \", \".join(task_files)" in source


class TestL2NoTODOOnly:
    def test_l2_happy_path_has_real_assertions(self):
        """L2 scripts must contain real expect() calls, not only TODOs."""
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            gen = L2ScenarioGenerator(ws / "simulations")
            slice = ValueSlice.model_validate({
                "id": "test_slice",
                "name": "Test Slice",
                "user_goal": "Create a task",
                "includes": ["task form", "submit button"],
            })
            # Use generate() which creates the output_dir
            scripts = gen.generate([slice])
            assert len(scripts) >= 1
            content = scripts[0].file_path.read_text(encoding="utf-8")

            assert "expect(" in content
            assert "// TODO: Add assertion" not in content

    def test_l2_error_path_has_real_assertions(self):
        """L2 error scripts must contain real expect() calls."""
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            gen = L2ScenarioGenerator(ws / "simulations")
            slice = ValueSlice.model_validate({
                "id": "test_slice",
                "name": "Test Slice",
                "user_goal": "Submit data",
                "includes": ["api call"],
            })
            scripts = gen.generate([slice])
            assert len(scripts) >= 2  # happy + error path
            error_script = scripts[1]
            content = error_script.file_path.read_text(encoding="utf-8")

            assert "expect(" in content


class TestRedTeamDecisionTraceability:
    def test_attack_has_decision_class(self):
        attack = RedTeamAttack(
            attack_id="RT-001",
            family="environment",
            attack="Subway scenario",
            target_decision="UI layout choice",
            decision_class="C",
            target_slice="slice_1",
        )
        assert attack.decision_class == "C"
        assert attack.target_slice == "slice_1"

    def test_redteam_report_includes_all_families(self):
        oracle = RedTeamOracle()
        from bagel.genesis.constitution import VisionConstitution
        constitution = VisionConstitution(
            product_name="TestProduct",
            north_star={"one_sentence": "Make testing easy"},
        )
        slice = ValueSlice.model_validate({
            "id": "slice_1",
            "name": "Core feature",
            "user_goal": "Complete main flow",
            "includes": ["feature1"],
        })
        report = oracle.run([slice], constitution)
        families = {a.family for a in report.attacks}
        assert "environment" in families
        assert "persona" in families
        assert "failure" in families
        assert "philosophy" in families
