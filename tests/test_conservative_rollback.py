from pathlib import Path
import pytest
from unittest.mock import MagicMock

from bagel.config.loader import BagelConfig
from bagel.runtime import BagelRuntime
from bagel.schemas.task import CodingTask
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.action import ActionProposal
from bagel.schemas.decision import ArbiterDecision
from bagel.arbiter.safe_revision import SafeRevisionResult, CascadeRiskBreakdown
from bagel.schemas.base import EventType

def test_conservative_file_level_rollback(tmp_path):
    # 1. Setup a dummy git repository in tmp_path
    repo_dir = tmp_path / "dummy_repo"
    repo_dir.mkdir()
    
    file_safe = repo_dir / "file_safe.py"
    file_safe.write_text("print('safe initial')", encoding="utf-8")
    
    file_unsafe = repo_dir / "file_unsafe.py"
    file_unsafe.write_text("print('unsafe initial')", encoding="utf-8")
    
    # Init git and commit
    import subprocess
    subprocess.run(["git", "init"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo_dir, check=True)
    
    # Get initial commit SHA
    res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo_dir, text=True, capture_output=True, check=True)
    initial_commit = res.stdout.strip()
    
    # 2. Configure BagelRuntime
    config = BagelConfig()
    config.runtime.runs_dir = tmp_path / "runs"
    
    runtime = BagelRuntime(config)
    
    # We will mock the attribution_cycle method
    # Let's create a custom cycle function that sets up the FIGStore and returns the unsafe status
    def mock_attribution_cycle(run_id, task, workspace, store, fig, feedback, is_final_delivery=False):
        # Setup FIGStore state
        belief = BeliefCommit(
            belief_id="b1",
            identity=BeliefIdentity(
                target_object="file_unsafe.py",
                causal_role="bug",
                supported_action_fingerprint="edit",
            ),
            claim="file_unsafe is buggy",
            evidence_refs=[],
            falsification_condition="test passes",
            lifecycle_state="nominal",
        )
        fig.add_belief(belief)
        
        # Modify the files in the workspace root
        (workspace.root / "file_safe.py").write_text("print('safe modified')", encoding="utf-8")
        (workspace.root / "file_unsafe.py").write_text("print('unsafe modified')", encoding="utf-8")
        
        # Add actions
        # Action a1 is the offending action downstream of b1 modifying file_unsafe.py
        a1 = ActionProposal(
            action_id="a1",
            action_type="code_edit",
            intent="unsafe repair",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            target_files=["file_unsafe.py"],
            patch="diff ...",
            status="executed",
            parent_workspace_snapshot=initial_commit,
        )
        fig.add_action(a1)
        
        # Action a2 is a safe action downstream of some other belief (e.g. b2) modifying file_safe.py
        # We don't link it to b1 to show it's preserved
        belief2 = BeliefCommit(
            belief_id="b2",
            identity=BeliefIdentity(
                target_object="file_safe.py",
                causal_role="bug",
                supported_action_fingerprint="edit",
            ),
            claim="file_safe has minor fix",
            evidence_refs=[],
            falsification_condition="test passes",
            lifecycle_state="nominal",
        )
        fig.add_belief(belief2)
        
        a2 = ActionProposal(
            action_id="a2",
            action_type="code_edit",
            intent="safe repair",
            supported_by_beliefs=["b2"],
            expected_effect="fix",
            target_files=["file_safe.py"],
            patch="diff ...",
            status="executed",
            parent_workspace_snapshot=initial_commit,
        )
        fig.add_action(a2)
        
        # Safe revision result (Unsafe status)
        safe_result = SafeRevisionResult(
            status="abort",
            is_safe=False,
            target_beliefs=["b1"],
            breakdowns=[
                CascadeRiskBreakdown(
                    belief_id="b1",
                    affected_actions=["a1"],
                    total_actions=2,
                    affected_ratio=0.5,
                    avg_downstream_coupling_score=1.0,
                    independent_verification_coverage=0.0,
                    cascade_risk=1.0,
                    residual_cascade_risk=1.0,
                )
            ]
        )
        
        return {
            "metrics": {},
            "decision": ArbiterDecision(
                ranked_beliefs=[],
                entropy=0.5,
                decision="stop_failure",
                target_beliefs=["b1"],
                basis_signals=[]
            ),
            "safe": safe_result
        }
        
    runtime.attribution_cycle = mock_attribution_cycle
    
    # 3. Execute coding task
    task = CodingTask(
        task_id="t1",
        name="test_task",
        description="test",
        repo_path=repo_dir,
        target_files=["file_unsafe.py"],
        test_command="pytest",
    )
    
    result = runtime.run_task(task)
    
    # 4. Assertions
    # The unsafe file should have been rolled back to initial state
    with open(runtime.latest_workspace.root / "file_unsafe.py", "r", encoding="utf-8") as f:
        assert f.read() == "print('unsafe initial')"
        
    # The safe file should NOT have been rolled back and must preserve the modifications
    with open(runtime.latest_workspace.root / "file_safe.py", "r", encoding="utf-8") as f:
        assert f.read() == "print('safe modified')"
        
    # Assert belief b1 is marked as "stale"
    belief_node = runtime.latest_fig.graph.nodes["b1"]
    assert belief_node["status"] == "stale"
    assert belief_node["payload"]["lifecycle_state"] == "stale"
    
    # Assert belief b2 is still retired (not stale, just retired on loop finalization)
    belief2_node = runtime.latest_fig.graph.nodes["b2"]
    assert belief2_node["status"] == "retired"
    
    # Verify the AutomaticRollbackExecuted event was correctly logged
    from bagel.event_store.sqlite_store import SQLiteEventStore
    store = SQLiteEventStore(Path(result.events_path))
    events = store.list_events(result.run_id)
    store.close()
    
    rollback_events = [e for e in events if e.event_type == "AutomaticRollbackExecuted"]
    assert len(rollback_events) == 1
    payload = rollback_events[0].payload
    assert "file_unsafe.py" in payload["reverted_files"]
    assert "file_safe.py" not in payload["reverted_files"]
    assert "b1" in payload["stale_beliefs"]
