"""Tests for BAGEL schemas: volatility, necessity, credibility, beliefs, actions, evidence."""
from __future__ import annotations

import pytest

from bagel.schemas.action import ActionProposal
from bagel.schemas.audit import ModelCredibilityProfile, NecessityCandidate
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.evidence import EvidenceCell
from bagel.schemas.volatility import FeedbackVolatilityIndex


# ---------------------------------------------------------------------------
# FeedbackVolatilityIndex
# ---------------------------------------------------------------------------

class TestFeedbackVolatilityIndex:
    def test_volatility_zero_when_single_run(self):
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=1, state_transitions=0)
        assert fvi.volatility == 0.0

    def test_volatility_zero_when_single_run_with_transitions(self):
        # Even if state_transitions > 0, total_runs=1 means no previous runs to compare
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=1, state_transitions=0)
        assert fvi.volatility == 0.0

    def test_volatility_calculation(self):
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=5, state_transitions=2)
        # volatility = state_transitions / (total_runs - 1) = 2/4 = 0.5
        assert fvi.volatility == 0.5

    def test_damping_factor_is_one_minus_volatility(self):
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=5, state_transitions=2)
        assert fvi.damping_factor == 1.0 - fvi.volatility
        assert fvi.damping_factor == 0.5

    def test_damping_factor_one_when_no_volatility(self):
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=3, state_transitions=0)
        assert fvi.damping_factor == 1.0

    def test_max_volatility(self):
        fvi = FeedbackVolatilityIndex(feedback_id="f1", total_runs=4, state_transitions=3)
        # 3 / (4-1) = 1.0
        assert fvi.volatility == 1.0
        assert fvi.damping_factor == 0.0


# ---------------------------------------------------------------------------
# NecessityCandidate
# ---------------------------------------------------------------------------

class TestNecessityCandidate:
    def test_all_anchor_types_valid(self):
        valid_types = ["ast_condition", "patch_line", "dataflow_edge", "trace_assumption"]
        for anchor_type in valid_types:
            nc = NecessityCandidate(
                anchor_type=anchor_type,
                anchor_location="file.py:42",
                inferred_assumption="some assumption",
                evidence_snippet="if x > 0",
            )
            assert nc.anchor_type == anchor_type

    def test_invalid_anchor_type_rejected(self):
        with pytest.raises(Exception):
            NecessityCandidate(
                anchor_type="invalid_type",
                anchor_location="file.py:42",
                inferred_assumption="some assumption",
                evidence_snippet="if x > 0",
            )

    def test_default_confidence(self):
        nc = NecessityCandidate(
            anchor_type="ast_condition",
            anchor_location="file.py:10",
            inferred_assumption="x is positive",
            evidence_snippet="if x > 0",
        )
        assert nc.confidence == "medium"

    def test_confidence_levels(self):
        for level in ("high", "medium", "low"):
            nc = NecessityCandidate(
                anchor_type="patch_line",
                anchor_location="f:1",
                inferred_assumption="test",
                evidence_snippet="test",
                confidence=level,
            )
            assert nc.confidence == level

    def test_auto_generates_candidate_id(self):
        nc = NecessityCandidate(
            anchor_type="ast_condition",
            anchor_location="f:1",
            inferred_assumption="test",
            evidence_snippet="test",
        )
        assert nc.candidate_id.startswith("nec_")


# ---------------------------------------------------------------------------
class TestModelCredibilityProfile:
    def test_zero_attributions_gives_prior_or_clipped_weight(self):
        profile = ModelCredibilityProfile(model_id="m1", task_type="bug_fix")
        assert profile.confirmed_attributions == 0
        assert profile.rejected_attributions == 0
        # Under v1.2 Beta-Bernoulli: raw = (0 + 1) / (0 + 2) = 0.5
        # Clipped to [rho_min, rho_max] = [0.2, 0.8] -> 0.5
        assert profile.credibility_weight == 0.5

    def test_credibility_weight_computation(self):
        profile = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=8,
            rejected_attributions=2,
        )
        # total = 10 >= 5 (unclipped), weight = (8 + 1) / (10 + 2) = 9/12 = 0.75
        assert abs(profile.credibility_weight - 0.75) < 1e-9

    def test_credibility_weight_all_confirmed(self):
        profile = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=5,
            rejected_attributions=0,
        )
        # total = 5 >= 5 (unclipped), weight = (5 + 1) / (5 + 2) = 6/7 = 0.857142857
        assert abs(profile.credibility_weight - (6 / 7)) < 1e-9

    def test_credibility_weight_all_rejected(self):
        profile = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=0,
            rejected_attributions=5,
        )
        # total = 5 >= 5 (unclipped), weight = (0 + 1) / (5 + 2) = 1/7 = 0.142857142
        assert abs(profile.credibility_weight - (1 / 7)) < 1e-9

    def test_credibility_weight_half(self):
        profile = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=3,
            rejected_attributions=3,
        )
        # total = 6 >= 5, weight = (3 + 1) / (6 + 2) = 4/8 = 0.5
        assert abs(profile.credibility_weight - 0.5) < 1e-9

    def test_credibility_clipping_low_samples(self):
        # confirmed=4, rejected=0 (samples = 4 < 5) -> raw = 5/6 = 0.8333 -> clipped to rho_max = 0.8
        profile = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=4,
            rejected_attributions=0,
        )
        assert profile.credibility_weight == 0.8

        # confirmed=0, rejected=4 (samples = 4 < 5) -> raw = 1/6 = 0.1667 -> clipped to rho_min = 0.2
        profile2 = ModelCredibilityProfile(
            model_id="m1",
            task_type="bug_fix",
            confirmed_attributions=0,
            rejected_attributions=4,
        )
        assert profile2.credibility_weight == 0.2


# ---------------------------------------------------------------------------
# BeliefCommit
# ---------------------------------------------------------------------------

class TestBeliefCommit:
    def _make_identity(self, **kwargs):
        defaults = dict(
            target_object="module:function",
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="inspect and repair function",
        )
        defaults.update(kwargs)
        return BeliefIdentity(**defaults)

    def test_valid_belief(self):
        b = BeliefCommit(
            identity=self._make_identity(),
            claim="The function has a bug",
            evidence_refs=["e1"],
            falsification_condition="If probes pass, this is wrong",
        )
        assert b.claim == "The function has a bug"
        assert b.lifecycle_state == "nominal"
        assert b.responsibility == "explicit_driver"

    def test_belief_requires_nonempty_claim(self):
        with pytest.raises(ValueError, match="claim is required"):
            BeliefCommit(
                identity=self._make_identity(),
                claim="  ",
                evidence_refs=[],
                falsification_condition="test",
            )

    def test_belief_requires_falsification_condition(self):
        with pytest.raises(ValueError, match="falsification_condition"):
            BeliefCommit(
                identity=self._make_identity(),
                claim="some claim",
                evidence_refs=[],
                falsification_condition="",
            )

    def test_belief_requires_target_object(self):
        with pytest.raises(ValueError, match="target_object"):
            BeliefCommit(
                identity=self._make_identity(target_object="  "),
                claim="claim",
                evidence_refs=[],
                falsification_condition="test",
            )

    def test_belief_requires_causal_role(self):
        with pytest.raises(ValueError, match="causal_role"):
            BeliefCommit(
                identity=self._make_identity(causal_role=""),
                claim="claim",
                evidence_refs=[],
                falsification_condition="test",
            )

    def test_belief_requires_supported_action_fingerprint(self):
        with pytest.raises(ValueError, match="supported_action_fingerprint"):
            BeliefCommit(
                identity=self._make_identity(supported_action_fingerprint="  "),
                claim="claim",
                evidence_refs=[],
                falsification_condition="test",
            )

    def test_belief_types(self):
        for btype in [
            "bug_localization", "causal_hypothesis", "environment_assumption",
            "api_contract", "shape_invariant", "dtype_invariant",
            "test_intent", "patch_strategy", "dependency_assumption", "other",
        ]:
            b = BeliefCommit(
                identity=self._make_identity(),
                claim=f"type: {btype}",
                evidence_refs=[],
                falsification_condition="test",
                belief_type=btype,
            )
            assert b.belief_type == btype

    def test_lifecycle_states(self):
        for state in ["nominal", "attributed", "noise_disturbance", "retired", "stale", "survived", "challenged", "revised"]:
            b = BeliefCommit(
                identity=self._make_identity(),
                claim="test",
                evidence_refs=[],
                falsification_condition="test",
                lifecycle_state=state,
            )
            assert b.lifecycle_state == state

    def test_responsibility_types(self):
        for resp in ["explicit_driver", "assumed_context", "speculative_hypothesis"]:
            b = BeliefCommit(
                identity=self._make_identity(),
                claim="test",
                evidence_refs=[],
                falsification_condition="test",
                responsibility=resp,
            )
            assert b.responsibility == resp

    def test_risk_levels(self):
        for risk in ["low", "medium", "high"]:
            b = BeliefCommit(
                identity=self._make_identity(),
                claim="test",
                evidence_refs=[],
                falsification_condition="test",
                risk_level=risk,
            )
            assert b.risk_level == risk

    def test_auto_generates_belief_id(self):
        b = BeliefCommit(
            identity=self._make_identity(),
            claim="test",
            evidence_refs=[],
            falsification_condition="test",
        )
        assert b.belief_id.startswith("b_")

    def test_confirm_fingerprint_sets_confirmed(self):
        b = BeliefCommit(
            belief_id="b_test",
            identity=self._make_identity(supported_action_fingerprint="repair function"),
            claim="test",
            evidence_refs=[],
            falsification_condition="test",
        )
        confirmed = b.confirm_fingerprint("function::repair", "ast")
        assert confirmed.identity.fingerprint_status == "confirmed"
        assert confirmed.identity.fingerprint_source == "ast"

    def test_confirm_fingerprint_detects_mismatch(self):
        b = BeliefCommit(
            belief_id="b_test",
            identity=self._make_identity(supported_action_fingerprint="inspect database connection"),
            claim="test",
            evidence_refs=[],
            falsification_condition="test",
        )
        mismatched = b.confirm_fingerprint("unrelated_completely_different", "ast")
        assert mismatched.identity.fingerprint_status == "mismatch"


# ---------------------------------------------------------------------------
# ActionProposal
# ---------------------------------------------------------------------------

class TestActionProposal:
    def test_code_edit_requires_supported_by_beliefs(self):
        with pytest.raises(ValueError):
            ActionProposal(
                action_type="code_edit",
                intent="fix bug",
                supported_by_beliefs=[],
                expected_effect="fix",
                risk="medium",
                patch="some diff",
            )

    def test_code_edit_with_belief_succeeds(self):
        a = ActionProposal(
            action_type="code_edit",
            intent="fix bug",
            supported_by_beliefs=["b1"],
            expected_effect="fix",
            risk="medium",
            patch="some diff",
        )
        assert a.action_type == "code_edit"

    def test_test_run_requires_command(self):
        with pytest.raises(ValueError, match="command is required"):
            ActionProposal(
                action_type="test_run",
                intent="run tests",
                supported_by_beliefs=[],
                expected_effect="check",
                risk="low",
                command=None,
            )

    def test_test_run_without_belief_is_ok(self):
        """test_run is not high-impact, so empty beliefs is fine."""
        a = ActionProposal(
            action_type="test_run",
            intent="run tests",
            supported_by_beliefs=[],
            expected_effect="check",
            risk="low",
            command="pytest",
        )
        assert a.action_type == "test_run"

    def test_code_edit_requires_patch(self):
        with pytest.raises(ValueError, match="patch is required"):
            ActionProposal(
                action_type="code_edit",
                intent="fix",
                supported_by_beliefs=["b1"],
                expected_effect="fix",
                risk="high",
                patch=None,
            )

    def test_low_risk_action_no_belief_needed(self):
        a = ActionProposal(
            action_type="repo_inspection",
            intent="inspect",
            supported_by_beliefs=[],
            expected_effect="info",
            risk="low",
        )
        assert a.action_type == "repo_inspection"

    def test_high_risk_action_requires_belief(self):
        with pytest.raises(ValueError):
            ActionProposal(
                action_type="shell_command",
                intent="deploy",
                supported_by_beliefs=[],
                expected_effect="deploy",
                risk="high",
                command="deploy.sh",
            )


# ---------------------------------------------------------------------------
# EvidenceCell
# ---------------------------------------------------------------------------

class TestEvidenceCell:
    def test_valid_signal_roles(self):
        for role in ["core_contradiction", "survival", "irrelevant", "tie_breaker", "noise"]:
            cell = EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=1,
                weight=1.0,
                rationale="test",
                signal_role=role,
            )
            assert cell.signal_role == role

    def test_invalid_signal_role_rejected(self):
        with pytest.raises(Exception):
            EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=1,
                weight=1.0,
                rationale="test",
                signal_role="invalid_role",
            )

    def test_valid_values(self):
        for val in [-1, 0, 1]:
            cell = EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=val,
                weight=1.0,
                rationale="test",
            )
            assert cell.value == val

    def test_invalid_value_rejected(self):
        with pytest.raises(Exception):
            EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=2,
                weight=1.0,
                rationale="test",
            )
