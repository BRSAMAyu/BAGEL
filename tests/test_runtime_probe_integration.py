from __future__ import annotations

import subprocess
from pathlib import Path

from bagel.config.loader import BagelConfig
from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.graph.fig_store import FIGStore
from bagel.repo.workspace import WorkspaceManager
from bagel.runtime import BagelRuntime
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeResult, ProbeSanityResult
from bagel.schemas.task import CodingTask


def _make_probe_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "bagel_target.py").write_text(
        "def target(values):\n"
        "    return values[0] + values[1]\n",
        encoding="utf-8",
    )
    tests = repo / "tests"
    tests.mkdir()
    (tests / "test_target.py").write_text(
        "from bagel_target import target\n\n"
        "def test_empty_values():\n"
        "    assert target([]) == 0\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo, check=True, stdout=subprocess.DEVNULL)
    return repo


def test_attribution_cycle_executes_accepted_probe_after_rejected_candidates(tmp_path: Path, monkeypatch) -> None:
    repo = _make_probe_repo(tmp_path)
    cfg = BagelConfig()
    cfg.runtime.runs_dir = tmp_path / "runs"
    cfg.probe.max_probes_per_failure = 1
    cfg.probe.volatility_reexecutions = 1
    runtime = BagelRuntime(cfg)

    def fake_sanity(probe, workspace):
        accepted = probe.mutation_operator == "boundary_index"
        return ProbeSanityResult(
            probe_id=probe.probe_id,
            accepted=accepted,
            status="accepted" if accepted else "rejected",
            reason="accepted" if accepted else "forced rejection",
            deterministic_checks={"forced": accepted},
        )

    def fake_execute(probe, workspace, logs_dir=None, test_command="python -m pytest -q", timeout=60):
        feedback = FeedbackNode(
            source="custom_test",
            result="failed",
            raw_output_ref="probe.log",
            signal_quality="valid_signal",
            observed_summary="boundary probe reproduced the failure",
            related_actions=[probe.probe_id],
        )
        return ProbeResult(probe=probe, feedback=feedback, generated_files=[])

    monkeypatch.setattr(runtime.probe_sanity, "check", fake_sanity)
    monkeypatch.setattr(runtime.probe_engine, "execute", fake_execute)

    workspace = WorkspaceManager(cfg.runtime.runs_dir).prepare(repo, "probe_run")
    store = SQLiteEventStore(workspace.run_dir / "events.sqlite")
    fig = FIGStore()
    task = CodingTask(
        task_id="probe_task",
        name="probe task",
        repo_path=repo,
        test_command="python -m pytest -q",
        description="Handle empty inputs.",
        target_files=["bagel_target.py"],
        target_symbol="bagel_target:missing",
    )
    belief = BeliefCommit(
        belief_id="b_probe",
        identity=BeliefIdentity(
            target_object="bagel_target:missing",
            causal_role="shape_invariant",
            supported_action_fingerprint="handle empty input",
        ),
        claim="target assumes at least two input values.",
        evidence_refs=["probe_task"],
        falsification_condition="empty input no longer fails",
    )
    fig.add_belief(belief)
    feedback = FeedbackNode(
        source="pytest",
        result="failed",
        raw_output_ref="pytest.log",
        signal_quality="valid_signal",
        observed_summary="IndexError in bagel_target target for empty values",
        touched_files=["bagel_target.py"],
    )
    fig.add_feedback(feedback)

    try:
        cycle = runtime.attribution_cycle("probe_run", task, workspace, store, fig, feedback)
        events = store.list_events("probe_run")
    finally:
        store.close()

    metrics = cycle["metrics"]
    assert metrics["probe_proposed_count"] >= 2
    assert metrics["probe_rejected_count"] >= 1
    assert metrics["probe_executed_count"] == 1
    assert metrics["valid_probe_rate"] == 1.0
    assert any(event.event_type == "ProbeExecuted" for event in events)
    assert any(event.event_type == "ProbeResultReceived" for event in events)


def test_attribution_metrics_merge_probe_counts_cumulatively(tmp_path: Path) -> None:
    cfg = BagelConfig()
    cfg.runtime.runs_dir = tmp_path / "runs"
    runtime = BagelRuntime(cfg)
    metrics = {
        "valid_probe_rate": 0.0,
        "noisy_probe_rate": 0.0,
        "probe_executed_count": 0,
        "probe_valid_count": 0,
        "probe_noisy_count": 0,
    }

    runtime._merge_attribution_metrics(
        metrics,
        {
            "probe_executed_count": 1,
            "probe_valid_count": 1,
            "probe_noisy_count": 0,
            "valid_probe_rate": 1.0,
            "entropy_reduction": 0.7,
        },
    )
    runtime._merge_attribution_metrics(
        metrics,
        {
            "probe_executed_count": 0,
            "probe_valid_count": 0,
            "probe_noisy_count": 0,
            "valid_probe_rate": 0.0,
            "entropy_reduction": 0.0,
        },
    )

    assert metrics["probe_executed_count"] == 1
    assert metrics["probe_valid_count"] == 1
    assert metrics["valid_probe_rate"] == 1.0
    assert metrics["entropy_reduction"] == 0.7
