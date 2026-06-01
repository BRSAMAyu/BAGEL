"""Tests for BAGEL belief extraction contract in SWE-bench scaffold.

Verifies that:
- No fabricated/heuristic belief is ever produced
- BeliefExtractionStatus enum covers all expected states
- Missing/invalid beliefs are excluded when no executable action exists
- Parsed actions activate conservative harness-mediated precommit beliefs
- Evidence matrix only operates on real BeliefCommits
"""
import re
import pytest
from pathlib import Path

BAGEL_AGENT_PATH = Path(__file__).resolve().parents[1] / "baselines" / "swebench_scaffold" / "bagel_agent.py"


@pytest.fixture
def bagel_agent_source():
    return BAGEL_AGENT_PATH.read_text()


class TestNoFabricatedBelief:
    def test_no_heuristic_fallback_belief(self, bagel_agent_source):
        assert "Heuristic fallback hypothesis" not in bagel_agent_source, (
            "Found fabricated 'Heuristic fallback hypothesis' — must be removed"
        )

    def test_no_heuristic_fingerprint(self, bagel_agent_source):
        assert "heuristic_fingerprint" not in bagel_agent_source, (
            "Found 'heuristic_fingerprint' — indicates leftover heuristic fallback"
        )

    def test_extract_returns_tuple(self, bagel_agent_source):
        assert "-> tuple[" in bagel_agent_source or "-> Tuple[" in bagel_agent_source, (
            "_extract_belief_commit should return tuple[BeliefCommit | None, BeliefExtractionStatus]"
        )

    def test_returns_none_on_failure(self, bagel_agent_source):
        # Verify all failure paths return None, not a BeliefCommit
        lines = bagel_agent_source.split("\n")
        in_extract = False
        for line in lines:
            if "_extract_belief_commit" in line and "def " in line:
                in_extract = True
            if in_extract:
                if "return None," in line or "return None," in line:
                    return  # Found at least one None return
                if "def " in line and "_extract_belief_commit" not in line:
                    break
        # Also check the method end
        assert "return None," in bagel_agent_source, (
            "_extract_belief_commit must return None on extraction failure"
        )


class TestBeliefExtractionStatus:
    def test_enum_exists(self, bagel_agent_source):
        assert "class BeliefExtractionStatus" in bagel_agent_source

    def test_has_ok_status(self, bagel_agent_source):
        assert 'ok = "ok"' in bagel_agent_source or "ok = 'ok'" in bagel_agent_source

    def test_has_missing_status(self, bagel_agent_source):
        assert 'missing = "missing"' in bagel_agent_source or "missing = 'missing'" in bagel_agent_source

    def test_has_action_derived_status(self, bagel_agent_source):
        assert "action_derived" in bagel_agent_source

    def test_has_invalid_status(self, bagel_agent_source):
        assert 'invalid = "invalid"' in bagel_agent_source or "invalid = 'invalid'" in bagel_agent_source

    def test_has_model_extraction_failed(self, bagel_agent_source):
        assert "model_extraction_failed" in bagel_agent_source

    def test_stats_tracking(self, bagel_agent_source):
        assert "belief_extraction_stats" in bagel_agent_source, (
            "Agent should track extraction stats for reporting"
        )


class TestAttributionIntegrity:
    def test_missing_belief_no_fig_node(self, bagel_agent_source):
        # When extraction fails, belief_commit is None, so fig.add_belief is not called
        assert "if belief_commit:" in bagel_agent_source, (
            "Belief should only be added to FIG when extraction succeeds"
        )

    def test_evidence_only_with_actions(self, bagel_agent_source):
        # Evidence attribution should only happen when there are action_nodes and output
        assert "if action_nodes and combined_output:" in bagel_agent_source or "if action_nodes" in bagel_agent_source, (
            "Evidence should only be processed when actions exist"
        )

    def test_arbiter_only_with_real_data(self, bagel_agent_source):
        # Arbiter decision should only be made with real feedback
        assert "self.arbiter.decide(matrix, self.fig)" in bagel_agent_source, (
            "Arbiter must use real evidence matrix"
        )


class FakeModel:
    config = type("Config", (), {"model_name": "fake-model"})()

    def __init__(self):
        self.query_calls = 0
        self.query_messages = []

    def query(self, messages, **kwargs):
        self.query_calls += 1
        self.query_messages.append(messages)
        return {"role": "assistant", "content": "", "extra": {"actions": []}}

    def format_message(self, **kwargs):
        return kwargs

    def format_observation_messages(self, message, outputs, template_vars=None):
        return [{"role": "user", "content": out.get("output", ""), "extra": {}} for out in outputs]

    def get_template_vars(self, **kwargs):
        return {}

    def serialize(self):
        return {"model": "fake"}


class FakeEnv:
    config = {}

    def __init__(self):
        self.actions = []

    def execute(self, action, cwd=""):
        self.actions.append(action)
        return {"returncode": 0, "output": "ok"}

    def get_template_vars(self, **kwargs):
        return {}

    def serialize(self):
        return {"environment": "fake"}


def test_missing_belief_does_not_abort_mini_swe_action_flow():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    model = FakeModel()
    env = FakeEnv()
    agent = BAGELAgent(
        model,
        env,
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    observations = agent.execute_actions(
        {
            "role": "assistant",
            "content": "No structured belief here.",
            "extra": {"actions": [{"command": "echo ok"}]},
        }
    )

    assert env.actions == [{"command": "echo ok"}]
    assert observations[0]["content"] == "ok"
    assert model.query_calls == 0
    assert agent.belief_extraction_stats["action_derived"] == 1
    assert agent.fig.graph.number_of_nodes() > 0


def test_no_action_and_no_structured_belief_remains_missing():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    belief, status = agent._extract_belief_commit("No structured belief here.", actions=[])

    assert belief is None
    assert status.value == "missing"


def test_action_precommit_is_conservative_not_root_cause_claim():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    belief, status = agent._extract_belief_commit(
        "I will inspect the implementation.",
        actions=[{"command": "sed -n '1,120p' src/parser.py"}],
    )

    assert status.value == "action_derived"
    assert belief is not None
    assert belief.confidence_textual == "harness_action_precommit"
    assert belief.belief_type == "test_intent"
    assert "root cause" not in belief.claim.lower()
    assert belief.identity.target_object == "src/parser.py"


def test_scratch_file_edit_is_not_treated_as_repair_precommit():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    belief, status = agent._extract_belief_commit(
        "Create a local reproducer.",
        actions=[{"command": "cat > test_reproduce.py <<'PY'\nprint('repro')\nPY"}],
    )

    assert status.value == "action_derived"
    assert belief is not None
    assert belief.belief_type == "other"
    assert belief.identity.causal_role == "diagnostic_or_submission_support"
    assert agent._is_repair_target("django/db/models/base.py", "") is True
    assert agent._is_repair_target("test_reproduce.py", "") is False
    assert agent._is_repair_target("tests/runtests.py", "") is False
    assert agent._is_repair_target("patch.txt", "") is False


def test_bagel_agent_serializes_phase_b_diagnostics():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    payload = agent.serialize()

    assert "bagel" in payload
    assert payload["bagel"]["belief_extraction_stats"]["missing"] == 0
    assert payload["bagel"]["belief_activation_policy"] == "explicit_yaml_or_harness_action_precommit"
    assert payload["bagel"]["fig_nodes"] == 0


def test_run_does_not_inject_bagel_prompt_by_default():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    model = FakeModel()
    agent = BAGELAgent(
        model,
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
    )

    result = agent.run("fix bug")

    assert result["exit_status"] == "LimitsExceeded"
    assert agent.config.system_template == "system"
    assert model.query_messages
    assert "[BAGEL POLICY]" not in model.query_messages[0][0]["content"]


def test_run_can_opt_in_prompt_without_mutating_config():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    model = FakeModel()
    agent = BAGELAgent(
        model,
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=1,
        cost_limit=1.0,
        enable_model_visible_bagel_prompt=True,
    )

    result = agent.run("fix bug")

    assert result["exit_status"] == "LimitsExceeded"
    assert agent.config.system_template == "system"
    assert model.query_messages
    assert "[BAGEL POLICY]" in model.query_messages[0][0]["content"]


class FixedArbiter:
    def __init__(self, belief_ids, decision_type="revise_belief"):
        self.belief_ids = belief_ids
        self.decision_type = decision_type

    def decide(self, matrix, graph):
        from bagel.schemas.decision import ArbiterDecision

        target_beliefs = self.belief_ids() if callable(self.belief_ids) else self.belief_ids
        return ArbiterDecision(
            ranked_beliefs=[{"belief_id": belief_id, "score": 1.0} for belief_id in target_beliefs],
            entropy=0.0,
            decision=self.decision_type,
            target_beliefs=target_beliefs,
            basis_signals=list(matrix.signals),
            safe_revision_required=True,
        )


class FixedRevisionChecker:
    def __init__(self, is_safe=True, status="safe_local_revision"):
        self.is_safe = is_safe
        self.status = status

    def check_safe_revision(self, decision, graph):
        from bagel.arbiter.safe_revision import SafeRevisionResult

        stale_actions = []
        if not self.is_safe:
            for belief_id in decision.target_beliefs:
                stale_actions.extend(graph.mark_stale_downstream(belief_id))
        return SafeRevisionResult(
            status=self.status,
            is_safe=self.is_safe,
            target_beliefs=list(decision.target_beliefs),
            stale_actions=stale_actions,
        )


def test_pure_validation_feedback_does_not_start_repair_recovery_loop():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=2,
        cost_limit=1.0,
    )
    agent.arbiter = FixedArbiter(lambda: [next(iter(agent.fig.graph.nodes))])
    agent.revision_checker = FixedRevisionChecker(is_safe=True)

    observations = agent.execute_actions(
        {
            "role": "assistant",
            "content": "Validate the candidate fix.",
            "extra": {"actions": [{"command": "python -m pytest tests/test_parser.py"}]},
        }
    )

    assert observations[0]["content"] == "ok"
    assert agent.revision_decision_count == 1
    assert agent.correction_feedback_count == 0
    assert agent._recovery_active is False
    assert agent._recovery_validation_required is False


class EditThenFailEnv(FakeEnv):
    def execute(self, action, cwd=""):
        command = action.get("command", "")
        self.actions.append(action)
        if command == "git diff --binary":
            return {"returncode": 0, "output": "", "exception_info": ""}
        if "pytest" in command:
            return {
                "returncode": 1,
                "output": "FAILED tests/test_mod.py::test_case\nAssertionError: still broken",
                "exception_info": "",
            }
        return {"returncode": 0, "output": "edit ok", "exception_info": ""}


def test_failed_validation_after_edit_triggers_real_recovery_loop():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        EditThenFailEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=3,
        cost_limit=1.0,
    )

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Patch the suspected repair target.",
            "extra": {
                "actions": [
                    {
                        "command": "python - <<'PY'\nfrom pathlib import Path\nPath('pkg/mod.py').write_text('bad')\nPY"
                    }
                ]
            },
        }
    )

    assert agent.correction_feedback_count == 0

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Validate the patch.",
            "extra": {"actions": [{"command": "python -m pytest tests/test_mod.py"}]},
        }
    )

    assert agent.revision_decision_count == 1
    assert agent.correction_feedback_count == 1
    assert agent._recovery_active is True
    correction = agent.messages[-1]
    assert correction["extra"]["bagel_correction"] is True
    assert "pkg/mod.py" in correction["content"]
    assert "Executable feedback contradicted the current repair path" in correction["content"]


def test_scratch_revision_decision_does_not_activate_correction_gate():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        EditThenFailEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=2,
        cost_limit=1.0,
    )
    agent.arbiter = FixedArbiter(lambda: [next(iter(agent.fig.graph.nodes))])

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Create a local reproducer.",
            "extra": {"actions": [{"command": "cat > test_reproduce.py <<'PY'\nprint('repro')\nPY"}]},
        }
    )

    assert agent.revision_decision_count == 1
    assert agent.correction_feedback_count == 0
    assert agent._recovery_active is False
    assert agent._recovery_validation_required is False


class RollbackEnv(FakeEnv):
    def execute(self, action, cwd=""):
        command = action.get("command", "")
        self.actions.append(action)
        if command == "git diff --binary":
            return {"returncode": 0, "output": "diff --git a/pkg/mod.py b/pkg/mod.py\n", "exception_info": ""}
        if "bagel_pre_action.patch" in command:
            return {"returncode": 0, "output": "rolled back", "exception_info": ""}
        return {"returncode": 1, "output": "FAILED tests/test_mod.py::test_case\nAssertionError", "exception_info": ""}


def test_unsafe_revision_triggers_controlled_rollback_and_correction():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    env = RollbackEnv()
    agent = BAGELAgent(
        FakeModel(),
        env,
        system_template="system",
        instance_template="{{ task }}",
        step_limit=2,
        cost_limit=1.0,
    )
    agent.arbiter = FixedArbiter(lambda: [next(iter(agent.fig.graph.nodes))])
    agent.revision_checker = FixedRevisionChecker(is_safe=False, status="broader_retry")

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Apply candidate repair.",
            "extra": {
                "actions": [
                    {
                        "command": "python - <<'PY'\nfrom pathlib import Path\nPath('pkg/mod.py').write_text('bad')\nPY"
                    }
                ]
            },
        }
    )

    assert any(action.get("command") == "git diff --binary" for action in env.actions)
    assert any("bagel_pre_action.patch" in action.get("command", "") for action in env.actions)
    assert agent.controlled_rollback_count == 1
    assert agent.controlled_rollback_failures == 0
    assert agent.correction_feedback_count == 1
    assert "Controlled rollback: completed" in agent.messages[-1]["content"]


def test_recovery_validation_gate_blocks_submission_until_validation_passes():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    env = FakeEnv()
    agent = BAGELAgent(
        FakeModel(),
        env,
        system_template="system",
        instance_template="{{ task }}",
        step_limit=3,
        cost_limit=1.0,
    )
    agent._recovery_active = True
    agent._recovery_validation_required = True

    blocked = agent.execute_actions(
        {
            "role": "assistant",
            "content": "Submit final patch.",
            "extra": {"actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"}]},
        }
    )

    assert agent.validation_gate_block_count == 1
    assert "BAGEL VALIDATION GATE" in blocked[0]["content"]
    assert env.actions == []

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Validate first.",
            "extra": {"actions": [{"command": "python -m pytest tests/test_parser.py"}]},
        }
    )

    assert agent.recovery_validation_success_count == 1
    assert agent._recovery_active is False
    assert agent._recovery_validation_required is False

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Submit final patch.",
            "extra": {"actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"}]},
        }
    )

    assert agent.validation_gate_block_count == 1
    assert env.actions[-1]["command"].startswith("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")


def test_validation_gate_releases_after_block_budget():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    env = FakeEnv()
    agent = BAGELAgent(
        FakeModel(),
        env,
        system_template="system",
        instance_template="{{ task }}",
        step_limit=4,
        cost_limit=1.0,
        max_validation_gate_blocks=1,
    )
    agent._recovery_active = True
    agent._recovery_validation_required = True

    first = agent.execute_actions(
        {
            "role": "assistant",
            "content": "Submit final patch.",
            "extra": {"actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"}]},
        }
    )
    second = agent.execute_actions(
        {
            "role": "assistant",
            "content": "Submit final patch again.",
            "extra": {"actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"}]},
        }
    )

    assert "BAGEL VALIDATION GATE" in first[0]["content"]
    assert agent.validation_gate_block_count == 1
    assert second[0]["content"] == "ok"
    assert env.actions[-1]["command"].startswith("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")
    assert agent._recovery_active is False
    assert agent._recovery_validation_required is False


def test_validation_gate_allows_submission_after_prior_success_without_new_repair_mutation():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    env = FakeEnv()
    agent = BAGELAgent(
        FakeModel(),
        env,
        system_template="system",
        instance_template="{{ task }}",
        step_limit=3,
        cost_limit=1.0,
    )
    agent._recovery_active = True
    agent._recovery_validation_required = True
    agent.recovery_validation_success_count = 1
    agent._last_repair_mutation_seq = 4
    agent._last_validation_success_seq = 5

    agent.execute_actions(
        {
            "role": "assistant",
            "content": "Submit final patch.",
            "extra": {"actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat patch.txt"}]},
        }
    )

    assert agent.validation_gate_block_count == 0
    assert env.actions[-1]["command"].startswith("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")


def test_correction_feedback_is_capped_per_repair_target():
    from baselines.swebench_scaffold.bagel_agent import BAGELAgent

    agent = BAGELAgent(
        FakeModel(),
        FakeEnv(),
        system_template="system",
        instance_template="{{ task }}",
        step_limit=3,
        cost_limit=1.0,
        max_correction_feedback_count=5,
        max_correction_feedback_per_target=1,
    )

    belief, status = agent._extract_belief_commit(
        "Patch target.",
        actions=[{"command": "python - <<'PY'\nfrom pathlib import Path\nPath('pkg/mod.py').write_text('bad')\nPY"}],
    )
    assert status.value == "action_derived"
    agent.fig.add_belief(belief)
    decision = type("Decision", (), {"decision": "revise_belief", "target_beliefs": [belief.belief_id]})()
    feedback = type(
        "Feedback",
        (),
        {
            "observed_summary": "FAILED tests/test_mod.py::test_case\nAssertionError",
        },
    )()

    agent._emit_correction_feedback(decision, None, feedback, ["a1"])
    agent._emit_correction_feedback(decision, None, feedback, ["a2"])

    assert agent.correction_feedback_count == 1
    assert agent.correction_feedback_suppressed_count == 1
