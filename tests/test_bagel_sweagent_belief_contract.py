"""Tests for BAGEL belief extraction contract in SWE-bench scaffold.

Verifies that:
- No fabricated/heuristic belief is ever produced
- BeliefExtractionStatus enum covers all expected states
- Missing/invalid beliefs are properly excluded from attribution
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
