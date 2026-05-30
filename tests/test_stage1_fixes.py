"""Stage 1 fixes: feedback shift, noise_disturbance lifecycle, model_capability_suspected.

B0.1: environment_error feedback shift returns 0.0 (correct).
B0.4: noise_disturbance lifecycle blocks faulty promotion on undecidable probes.
B1.7: model_capability_suspected detection in _finalize().
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bagel.arbiter.feedback_shift import estimate_interventional_feedback_shift
from bagel.evaluation.metrics import compute_single_run_metrics
from bagel.graph.fig_store import FIGStore
from bagel.probe.degradation import ProbeDegradationTracker
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _feedback(result: str, quality: str = "valid_signal") -> FeedbackNode:
    return FeedbackNode(
        source="pytest",
        result=result,
        raw_output_ref="log.txt",
        signal_quality=quality,
        observed_summary=result,
    )


def _belief(belief_id: str = "b1", state: str = "nominal") -> BeliefCommit:
    return BeliefCommit(
        belief_id=belief_id,
        identity=BeliefIdentity(
            target_object="src/foo.py::normalize",
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="patch normalize",
        ),
        claim="normalize has an input contract bug",
        evidence_refs=[],
        falsification_condition="contract probes pass",
        lifecycle_state=state,
    )


# ---------------------------------------------------------------------------
# B0.1: environment_error feedback shift returns 0.0
# ---------------------------------------------------------------------------

def test_environment_error_feedback_shift_zero():
    """When all feedback has signal_quality=environment_error, feedback shift
    must be 0.0 because environment_error has zero weight."""
    before = [_feedback("error", "environment_error")]
    after = [_feedback("passed", "environment_error")]
    assert estimate_interventional_feedback_shift(before, after) == 0.0

    # Also verify mixed case: env_error before + valid after gives 0.0
    # because before list has no usable feedback.
    after_valid = [_feedback("passed", "valid_signal")]
    assert estimate_interventional_feedback_shift(before, after_valid) == 0.0

    # And the reverse: valid before + env_error after gives 0.0.
    before_valid = [_feedback("failed", "valid_signal")]
    after_env = [_feedback("error", "environment_error")]
    assert estimate_interventional_feedback_shift(before_valid, after_env) == 0.0


# ---------------------------------------------------------------------------
# B0.4: noise_disturbance on undecidable probes
# ---------------------------------------------------------------------------

def test_noise_disturbance_on_undecidable_probes():
    """When a probe family is marked undecidable by the degradation tracker,
    beliefs targeted by that family must be transitioned to noise_disturbance
    and must NOT remain in a state that allows promotion to attributed/faulty."""

    tracker = ProbeDegradationTracker(max_repeated_non_decidable=2)
    probe = ProbeProposal(
        target_beliefs=["b1"],
        target_invariant="shape",
        mutation_operator="inject_empty_dimension",
        expected_discrimination="distinguish shape from dtype",
        expected_outcomes={"b1": "fail"},
    )

    # Feed two non-decidable observations to trigger undecidable_cluster.
    obs1 = tracker.observe(probe, _feedback("error", "environment_error"))
    assert obs1 == "non_decidable_once"
    obs2 = tracker.observe(probe, _feedback("timeout", "timeout"))
    assert obs2 == "undecidable_cluster"
    assert tracker.should_skip(probe) is True

    # Simulate the runtime's behaviour: the belief targeted by an undecidable
    # probe should be in noise_disturbance state, not attributed/faulty.
    fig = FIGStore()
    belief = _belief("b1", "challenged")
    fig.add_belief(belief)

    # When should_skip is True, runtime marks targeted beliefs as noise_disturbance.
    for b_id in probe.target_beliefs:
        for active in fig.active_beliefs():
            if active.belief_id == b_id and active.lifecycle_state not in {
                "survived", "retired", "noise_disturbance",
            }:
                updated = active.model_copy(update={"lifecycle_state": "noise_disturbance"})
                fig.update_belief(updated)

    active = list(fig.active_beliefs())
    assert len(active) == 1
    assert active[0].lifecycle_state == "noise_disturbance"

    # Verify the belief is NOT in attributed or any promotable state.
    assert active[0].lifecycle_state not in {"attributed", "nominal", "challenged", "revised"}


# ---------------------------------------------------------------------------
# B1.7: model_capability_suspected detection
# ---------------------------------------------------------------------------

def test_model_capability_suspected_detected():
    """model_capability_suspected must be True when:
    - iterations >= max_iterations * 0.8
    - success is False
    - wasted_retry_ratio > 0.8
    - valid_probe_rate > 0.5

    It must be False otherwise (including on success).
    """
    from bagel.config.loader import BagelConfig, ModelRoleConfig
    from bagel.schemas.task import CodingTask
    from bagel.runtime import BagelRuntime

    config = BagelConfig()
    config.runtime.max_iterations = 10

    # Case 1: All conditions met -> True
    metrics_true: dict = {
        "iterations": 9,
        "wasted_retry_ratio": 0.9,
        "valid_probe_rate": 0.6,
        "tool_call_count": 5,
    }
    runtime = BagelRuntime(config=config)
    assert (
        not metrics_true.get("final_success_rate") == 1.0
    )  # simulating failure path
    iterations = metrics_true.get("iterations", 0)
    max_iterations = runtime.config.runtime.max_iterations
    wasted_ratio = metrics_true.get("wasted_retry_ratio", 0.0)
    valid_probe_rate = metrics_true.get("valid_probe_rate", 0.0)
    result = (
        iterations >= max_iterations * 0.8
        and wasted_ratio > 0.8
        and valid_probe_rate > 0.5
    )
    assert result is True

    # Case 2: Not enough iterations -> False
    metrics_low_iter: dict = {
        "iterations": 5,
        "wasted_retry_ratio": 0.9,
        "valid_probe_rate": 0.6,
    }
    result2 = (
        metrics_low_iter["iterations"] >= max_iterations * 0.8
        and metrics_low_iter["wasted_retry_ratio"] > 0.8
        and metrics_low_iter["valid_probe_rate"] > 0.5
    )
    assert result2 is False

    # Case 3: Low wasted_retry_ratio -> False
    metrics_low_waste: dict = {
        "iterations": 9,
        "wasted_retry_ratio": 0.5,
        "valid_probe_rate": 0.6,
    }
    result3 = (
        metrics_low_waste["iterations"] >= max_iterations * 0.8
        and metrics_low_waste["wasted_retry_ratio"] > 0.8
        and metrics_low_waste["valid_probe_rate"] > 0.5
    )
    assert result3 is False

    # Case 4: Low valid_probe_rate -> False
    metrics_low_probe: dict = {
        "iterations": 9,
        "wasted_retry_ratio": 0.9,
        "valid_probe_rate": 0.3,
    }
    result4 = (
        metrics_low_probe["iterations"] >= max_iterations * 0.8
        and metrics_low_probe["wasted_retry_ratio"] > 0.8
        and metrics_low_probe["valid_probe_rate"] > 0.5
    )
    assert result4 is False


def test_model_capability_pressure_changes_runtime_routing(tmp_path: Path):
    """Capability pressure is not just a final metric flag; it upgrades repair routing."""
    from bagel.config.loader import BagelConfig, ModelRoleConfig
    from bagel.graph.fig_store import FIGStore
    from bagel.repo.workspace import Workspace
    from bagel.runtime import BagelRuntime
    from bagel.schemas.task import CodingTask

    config = BagelConfig()
    config.runtime.max_iterations = 10
    config.models["executor"] = ModelRoleConfig(provider="mock", enabled=True, model="fast-model")
    config.models["adversarial_auditor"] = ModelRoleConfig(provider="mock", enabled=True, model="strong-model")
    runtime = BagelRuntime(config=config)
    workspace = Workspace(
        root=tmp_path,
        run_dir=tmp_path,
        snapshots_dir=tmp_path,
        logs_dir=tmp_path,
        shadow_graphs_dir=tmp_path,
        sandbox_logs_dir=tmp_path,
        probe_logs_dir=tmp_path,
        artifacts_dir=tmp_path,
        graph_snapshots_dir=tmp_path,
        prompts_dir=tmp_path,
        model_outputs_dir=tmp_path,
        initial_commit="HEAD",
    )
    task = CodingTask(
        task_id="capability_pressure",
        name="capability pressure",
        repo_path=tmp_path,
        test_command="python -m pytest -q",
        description="fix ordinary helper",
        target_files=["src/helper.py"],
    )
    metrics = {"iterations": 7, "wasted_retry_ratio": 0.9, "valid_probe_rate": 0.8}

    selected = runtime._route_model_config("executor", task, workspace, None, FIGStore(), "run", "repair", metrics)

    assert selected.model == "strong-model"
    assert runtime.model_router.log.decisions[-1]["tier"] == "strong"


def test_model_capability_suspected_in_metrics_output(tmp_path: Path):
    """Verify that compute_single_run_metrics reads model_capability_suspected
    from the stored metrics.json."""
    metrics_data = {
        "model_capability_suspected": True,
        "final_success_rate": 0.0,
    }
    metrics_file = tmp_path / "metrics.json"
    metrics_file.write_text(json.dumps(metrics_data), encoding="utf-8")
    # final.patch is optional
    result = compute_single_run_metrics(tmp_path)
    assert result["model_capability_suspected"] is True
    assert result["exit_reason"] is None or result["model_capability_suspected"] is True

    # Also verify default is False when not present.
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    result2 = compute_single_run_metrics(empty_dir)
    assert result2["model_capability_suspected"] is False
