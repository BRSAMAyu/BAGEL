"""Tests for executor: belief proposals, identity backfill, action-belief validation, FIG projection."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from bagel.agents.executor import (
    DeterministicExecutor,
    backfill_belief_identity,
    project_fig_slice_for_executor,
    validate_action_belief_link,
)
from bagel.graph.fig_store import FIGStore
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.task import CodingTask


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_task(**kwargs):
    defaults = dict(
        task_id="t1",
        name="test_task",
        repo_path=Path("/tmp/fake_repo"),
        test_command="python -m pytest -q",
        description="Fix broadcast bug",
        target_files=["bagel_target.py"],
        target_symbol="bagel_target:add_broadcast",
    )
    defaults.update(kwargs)
    return CodingTask(**defaults)


def _make_belief(**kwargs):
    defaults = dict(
        belief_id="b1",
        identity=BeliefIdentity(
            target_object="module:function",
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="inspect and repair function",
        ),
        claim="The function has a bug",
        evidence_refs=["e1"],
        falsification_condition="If probes pass, belief is wrong",
    )
    defaults.update(kwargs)
    return BeliefCommit(**defaults)


# ---------------------------------------------------------------------------
# DeterministicExecutor.propose_initial_belief
# ---------------------------------------------------------------------------

class TestProposeInitialBelief:
    def test_returns_valid_belief_commit(self):
        executor = DeterministicExecutor()
        task = _make_task()
        belief = executor.propose_initial_belief(task)
        assert isinstance(belief, BeliefCommit)
        assert belief.claim
        assert belief.identity.target_object
        assert belief.falsification_condition

    def test_belief_identity_starts_provisional(self):
        executor = DeterministicExecutor()
        task = _make_task()
        belief = executor.propose_initial_belief(task)
        assert belief.identity.fingerprint_status == "provisional"

    def test_belief_responsibility_is_explicit_driver(self):
        executor = DeterministicExecutor()
        task = _make_task()
        belief = executor.propose_initial_belief(task)
        assert belief.responsibility == "explicit_driver"

    def test_broadcast_task_gets_shape_invariant_type(self):
        executor = DeterministicExecutor()
        task = _make_task(description="Fix a shape broadcast mismatch")
        belief = executor.propose_initial_belief(task)
        assert belief.belief_type == "shape_invariant"

    def test_non_broadcast_task_gets_bug_localization(self):
        executor = DeterministicExecutor()
        task = _make_task(description="Fix the off-by-one error")
        belief = executor.propose_initial_belief(task)
        assert belief.belief_type == "bug_localization"


# ---------------------------------------------------------------------------
# propose_context_beliefs
# ---------------------------------------------------------------------------

class TestProposeContextBeliefs:
    def test_returns_context_and_speculative(self):
        executor = DeterministicExecutor()
        task = _make_task(description="Fix a broadcast shape issue")
        beliefs = executor.propose_context_beliefs(task)
        responsibilities = [b.responsibility for b in beliefs]
        assert "assumed_context" in responsibilities
        # broadcast in description should also produce speculative_hypothesis
        assert "speculative_hypothesis" in responsibilities

    def test_assumed_context_includes_environment(self):
        executor = DeterministicExecutor()
        task = _make_task(description="Fix the null pointer issue")
        beliefs = executor.propose_context_beliefs(task)
        context = [b for b in beliefs if b.responsibility == "assumed_context"]
        assert len(context) >= 1
        # First should be Python runtime assumption
        assert any("Python" in b.claim for b in context)

    def test_no_speculative_for_non_broadcast(self):
        executor = DeterministicExecutor()
        task = _make_task(description="Fix the off-by-one error")
        beliefs = executor.propose_context_beliefs(task)
        speculative = [b for b in beliefs if b.responsibility == "speculative_hypothesis"]
        assert len(speculative) == 0


# ---------------------------------------------------------------------------
# backfill_belief_identity
# ---------------------------------------------------------------------------

class TestBackfillBeliefIdentity:
    def test_provisional_to_confirmed_when_fingerprints_match(self):
        belief = _make_belief(
            identity=BeliefIdentity(
                target_object="mod:f",
                causal_role="bug",
                supported_action_fingerprint="inspect and repair mod function",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            )
        )
        action = ActionProposal(
            action_type="code_edit",
            intent="fix f",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="low",
            patch="diff",
            materialized_fingerprint="mod::f::repair_function",
        )
        analyzer = MagicMock()
        updated, is_mismatch = backfill_belief_identity(belief, action, analyzer)
        assert updated.identity.fingerprint_status == "confirmed"
        assert updated.identity.fingerprint_source == "ast"
        assert is_mismatch is False

    def test_provisional_to_mismatch_when_fingerprints_diverge(self):
        belief = _make_belief(
            identity=BeliefIdentity(
                target_object="mod:f",
                causal_role="bug",
                supported_action_fingerprint="inspect and repair function parameter validation logic",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            )
        )
        action = ActionProposal(
            action_type="code_edit",
            intent="fix",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="low",
            patch="diff",
            materialized_fingerprint="completely_unrelated_xyzw_abcde_target",
        )
        analyzer = MagicMock()
        updated, is_mismatch = backfill_belief_identity(belief, action, analyzer)
        assert updated.identity.fingerprint_status == "mismatch"
        assert is_mismatch is True

    def test_no_change_for_already_confirmed(self):
        belief = _make_belief(
            identity=BeliefIdentity(
                target_object="mod:f",
                causal_role="bug",
                supported_action_fingerprint="repair f",
                fingerprint_status="confirmed",
                fingerprint_source="ast",
            )
        )
        action = ActionProposal(
            action_type="code_edit",
            intent="fix",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="low",
            patch="diff",
            materialized_fingerprint="something_else",
        )
        analyzer = MagicMock()
        updated, is_mismatch = backfill_belief_identity(belief, action, analyzer)
        # Should not change because already confirmed
        assert updated.identity.fingerprint_status == "confirmed"
        assert is_mismatch is False

    def test_no_fingerprint_returns_unchanged(self):
        belief = _make_belief()
        action = ActionProposal(
            action_type="code_edit",
            intent="fix",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="low",
            patch="diff",
            materialized_fingerprint=None,
        )
        analyzer = MagicMock()
        updated, is_mismatch = backfill_belief_identity(belief, action, analyzer)
        assert updated.identity.fingerprint_status == "provisional"


# ---------------------------------------------------------------------------
# validate_action_belief_link
# ---------------------------------------------------------------------------

class TestValidateActionBeliefLink:
    def test_code_edit_without_belief_returns_false(self):
        belief = _make_belief()
        action = ActionProposal(
            action_type="code_edit",
            intent="fix",
            supported_by_beliefs=["other_belief"],
            expected_effect="fix",
            risk="low",
            patch="diff",
        )
        assert validate_action_belief_link(action, belief) is False

    def test_code_edit_with_matching_belief_returns_true(self):
        belief = _make_belief(belief_id="b1")
        action = ActionProposal(
            action_type="code_edit",
            intent="fix",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="low",
            patch="diff",
        )
        assert validate_action_belief_link(action, belief) is True

    def test_test_run_without_belief_returns_true(self):
        """test_run is not high-impact, so no belief required."""
        belief = _make_belief()
        action = ActionProposal(
            action_type="test_run",
            intent="run tests",
            supported_by_beliefs=[],
            expected_effect="check",
            risk="low",
            command="pytest",
        )
        assert validate_action_belief_link(action, belief) is True


# ---------------------------------------------------------------------------
# project_fig_slice_for_executor
# ---------------------------------------------------------------------------

class TestProjectFigSlice:
    def test_returns_string_summary(self):
        fig = FIGStore()
        belief = _make_belief(
            belief_id="b1",
            claim="The function is buggy",
            lifecycle_state="nominal",
        )
        fig.add_belief(belief)
        summary = project_fig_slice_for_executor(fig)
        assert isinstance(summary, str)
        assert "b1" in summary
        assert "projected slice" in summary.lower() or "Full FIG" in summary

    def test_empty_fig_returns_minimal_summary(self):
        fig = FIGStore()
        summary = project_fig_slice_for_executor(fig)
        assert isinstance(summary, str)
        assert "0 beliefs" in summary or "0 actions" in summary

    def test_challenged_beliefs_appear_first(self):
        fig = FIGStore()
        challenged = _make_belief(
            belief_id="b_challenged",
            claim="Challenged belief",
            lifecycle_state="challenged",
        )
        nominal = _make_belief(
            belief_id="b_nominal",
            claim="Nominal belief",
            lifecycle_state="nominal",
        )
        fig.add_belief(challenged)
        fig.add_belief(nominal)
        summary = project_fig_slice_for_executor(fig)
        assert "CHALLENGED BELIEFS" in summary
        assert "b_challenged" in summary
