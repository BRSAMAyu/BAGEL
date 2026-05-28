from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from bagel.memory.working_memory import WorkingMemory
from bagel.memory.trace_recorder import TraceRecorder
from bagel.aci.tool_augmented_executor import ToolAugmentedExecutor, StepDecision
from bagel.aci.navigation import FindFileTool
from bagel.aci.context_manager import ContextManager
from bagel.schemas.task import CodingTask, AgentConfig
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.action import ActionProposal


def test_working_memory():
    mem = WorkingMemory()
    mem.record_step("think view", "view", {"path": "a.py"}, "code here", True)
    assert len(mem.steps) == 1
    
    formatted = mem.format_history_for_model()
    assert "think view" in formatted
    assert "view" in formatted
    assert "code here" in formatted


def test_trace_recorder():
    rec = TraceRecorder()
    rec.record_event("TaskStarted", "runtime", {"task_id": "123"})
    summary = rec.get_summary()
    assert summary["total_steps"] == 1
    assert summary["events"][0]["event_type"] == "TaskStarted"


def test_tool_augmented_executor_fallback(tmp_path):
    gateway = MagicMock()
    role_config = MagicMock()
    role_config.enabled = False
    
    # Create deterministic fallback mock
    fallback = MagicMock()
    expected_action = ActionProposal(
        action_type="code_edit",
        intent="mock intent",
        supported_by_beliefs=["b1"],
        expected_effect="mock effect",
        patch="diff_patch",
    )
    fallback.propose_repair_action.return_value = expected_action

    executor = ToolAugmentedExecutor(gateway, role_config, fallback=fallback)
    
    task = CodingTask(name="test", repo_path=tmp_path, test_command="pytest", description="desc")
    belief = BeliefCommit.model_validate({
        "belief_id": "b1",
        "lifecycle_state": "nominal",
        "responsibility": "explicit_driver",
        "belief_type": "bug_localization",
        "claim": "claim text",
        "evidence_refs": ["test"],
        "identity": {
            "target_object": "obj",
            "causal_role": "role",
            "supported_action_fingerprint": "fingerprint",
            "fingerprint_status": "provisional",
            "fingerprint_source": "intent",
        },
        "falsification_condition": "falsify",
        "valid_while": [],
        "valid_while_structured": [],
        "supported_actions": [],
    })
    
    ctx = ContextManager()
    tool = FindFileTool()
    
    action = executor.propose_repair_with_tools(
        task=task,
        belief=belief,
        workspace=tmp_path,
        tools=[tool],
        context_manager=ctx,
    )
    
    assert action.patch == "diff_patch"
    assert action.intent == "mock intent"
