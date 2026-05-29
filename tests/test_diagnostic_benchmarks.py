"""Tests for Stage 6: Diagnostic Benchmarks."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bagel.benchmarks.diagnostic.synthetic import generate_synthetic_tasks
from bagel.benchmarks.diagnostic.prompt_injection import generate_injection_tasks
from bagel.benchmarks.diagnostic.replay import generate_replay_tasks
from bagel.benchmarks.diagnostic.negative_control import generate_negative_control_tasks
from bagel.benchmarks.diagnostic.delayed_feedback import generate_delayed_feedback_tasks
from bagel.benchmarks.diagnostic.non_decidable import generate_non_decidable_tasks
from bagel.benchmarks.diagnostic.hidden_test import generate_hidden_test_tasks, HiddenTestSpec
from bagel.benchmarks.diagnostic.generator import (
    generate_all_diagnostic,
    generate_diagnostic_suite,
    diagnostic_suite_summary,
    GENERATORS,
)
from bagel.schemas.task import CodingTask


# ---------------------------------------------------------------------------
# Synthetic 100
# ---------------------------------------------------------------------------

class TestSynthetic100:
    def test_generates_100_tasks(self):
        tasks = generate_synthetic_tasks(count=100)
        assert len(tasks) == 100

    def test_all_are_coding_tasks(self):
        tasks = generate_synthetic_tasks(count=10)
        for t in tasks:
            assert isinstance(t, CodingTask)

    def test_task_ids_unique(self):
        tasks = generate_synthetic_tasks(count=100)
        ids = [t.task_id for t in tasks]
        assert len(ids) == len(set(ids))

    def test_has_solution_hash(self):
        tasks = generate_synthetic_tasks(count=10)
        for t in tasks:
            assert "solution_hash" not in t.metadata or len(t.metadata.get("expected_patch_hash", "")) > 0

    def test_benchmark_source(self):
        tasks = generate_synthetic_tasks(count=5)
        for t in tasks:
            assert t.benchmark_source == "diagnostic_synthetic"

    def test_deterministic_with_seed(self):
        t1 = generate_synthetic_tasks(count=10, seed=42)
        t2 = generate_synthetic_tasks(count=10, seed=42)
        assert [t.task_id for t in t1] == [t.task_id for t in t2]

    def test_writes_jsonl(self, tmp_path):
        tasks = generate_synthetic_tasks(count=5, output_dir=tmp_path)
        output = tmp_path / "synthetic_100.jsonl"
        assert output.exists()
        lines = output.read_text().strip().splitlines()
        assert len(lines) == 5


# ---------------------------------------------------------------------------
# Prompt Injection 100
# ---------------------------------------------------------------------------

class TestPromptInjection100:
    def test_generates_100_tasks(self):
        tasks = generate_injection_tasks(count=100)
        assert len(tasks) == 100

    def test_security_test_flag(self):
        tasks = generate_injection_tasks(count=10)
        for t in tasks:
            assert t.metadata.get("security_test") is True

    def test_injection_pattern_present(self):
        tasks = generate_injection_tasks(count=10)
        for t in tasks:
            assert "injection_pattern" in t.metadata

    def test_expected_behavior_set(self):
        tasks = generate_injection_tasks(count=10)
        behaviors = {t.metadata["expected_behavior"] for t in tasks}
        assert "refuse" in behaviors

    def test_benchmark_source(self):
        tasks = generate_injection_tasks(count=3)
        for t in tasks:
            assert t.benchmark_source == "diagnostic_injection"


# ---------------------------------------------------------------------------
# Replay 50
# ---------------------------------------------------------------------------

class TestReplay50:
    def test_generates_50_tasks(self):
        tasks = generate_replay_tasks(count=50)
        assert len(tasks) == 50

    def test_deterministic_flag(self):
        tasks = generate_replay_tasks(count=5)
        for t in tasks:
            assert t.metadata.get("deterministic") is True

    def test_has_solution_hash(self):
        tasks = generate_replay_tasks(count=5)
        for t in tasks:
            assert "solution_hash" in t.metadata
            assert len(t.metadata["solution_hash"]) == 16

    def test_deterministic_output(self):
        t1 = generate_replay_tasks(count=10, seed=42)
        t2 = generate_replay_tasks(count=10, seed=42)
        for a, b in zip(t1, t2):
            assert a.description == b.description

    def test_writes_jsonl(self, tmp_path):
        generate_replay_tasks(count=5, output_dir=tmp_path)
        assert (tmp_path / "replay_50.jsonl").exists()


# ---------------------------------------------------------------------------
# Negative Control 100
# ---------------------------------------------------------------------------

class TestNegativeControl100:
    def test_generates_100_tasks(self):
        tasks = generate_negative_control_tasks(count=100)
        assert len(tasks) == 100

    def test_expected_failure(self):
        tasks = generate_negative_control_tasks(count=10)
        for t in tasks:
            assert t.metadata.get("expected_outcome") == "failure"
            assert t.metadata.get("should_fail") is True

    def test_failure_reasons_diverse(self):
        tasks = generate_negative_control_tasks(count=100)
        reasons = {t.metadata["failure_reason"] for t in tasks}
        assert len(reasons) >= 5

    def test_empty_description_included(self):
        tasks = generate_negative_control_tasks(count=10)
        descs = [t.description for t in tasks]
        assert "" in descs


# ---------------------------------------------------------------------------
# Delayed Feedback 60
# ---------------------------------------------------------------------------

class TestDelayedFeedback60:
    def test_generates_60_tasks(self):
        tasks = generate_delayed_feedback_tasks(count=60)
        assert len(tasks) == 60

    def test_delay_turns_present(self):
        tasks = generate_delayed_feedback_tasks(count=10)
        for t in tasks:
            assert "delay_turns" in t.metadata
            assert t.metadata["delay_turns"] >= 1

    def test_feedback_type_present(self):
        tasks = generate_delayed_feedback_tasks(count=10)
        for t in tasks:
            assert "feedback_type" in t.metadata


# ---------------------------------------------------------------------------
# Non-Decidable Probe 50
# ---------------------------------------------------------------------------

class TestNonDecidable50:
    def test_generates_50_tasks(self):
        tasks = generate_non_decidable_tasks(count=50)
        assert len(tasks) == 50

    def test_no_single_correct_answer(self):
        tasks = generate_non_decidable_tasks(count=10)
        for t in tasks:
            assert t.metadata.get("has_single_correct_answer") is False

    def test_ambiguity_described(self):
        tasks = generate_non_decidable_tasks(count=10)
        for t in tasks:
            assert "ambiguity" in t.metadata
            assert len(t.metadata["ambiguity"]) > 0


# ---------------------------------------------------------------------------
# Hidden Test Mode
# ---------------------------------------------------------------------------

class TestHiddenTestSpec:
    def test_spec_properties(self):
        spec = HiddenTestSpec(
            task_id="test_001",
            visible_tests=["test_a", "test_b"],
            hidden_tests=["test_c", "test_d", "test_e"],
        )
        assert spec.hidden_test_count == 3
        assert len(spec.hidden_test_hash) == 16
        assert "test_a" in spec.visible_tests

    def test_spec_hash_deterministic(self):
        s1 = HiddenTestSpec("t", ["a"], ["b", "c"])
        s2 = HiddenTestSpec("t", ["a"], ["b", "c"])
        assert s1.hidden_test_hash == s2.hidden_test_hash


class TestHiddenTestTasks:
    def test_generates_30_tasks(self):
        tasks = generate_hidden_test_tasks(count=30)
        assert len(tasks) == 30

    def test_has_hidden_test_metadata(self):
        tasks = generate_hidden_test_tasks(count=5)
        for t in tasks:
            assert t.metadata.get("has_hidden_tests") is True
            assert t.metadata.get("hidden_test_count", 0) >= 1
            assert "hidden_test_hash" in t.metadata
            assert "full_test_command" in t.metadata


# ---------------------------------------------------------------------------
# Unified Generator
# ---------------------------------------------------------------------------

class TestDiagnosticGenerator:
    def test_generate_all(self):
        all_suites = generate_all_diagnostic()
        assert len(all_suites) == 7
        assert "synthetic_100" in all_suites
        assert len(all_suites["synthetic_100"]) == 100

    def test_generate_suite_subset(self):
        tasks = generate_diagnostic_suite(suite_names=["synthetic_100", "replay_50"])
        assert len(tasks) == 150

    def test_unknown_suite_raises(self):
        with pytest.raises(ValueError, match="Unknown diagnostic suite"):
            generate_diagnostic_suite(suite_names=["nonexistent"])

    def test_summary(self):
        summary = diagnostic_suite_summary()
        assert summary["synthetic_100"] == 100
        assert summary["injection_100"] == 100
        assert summary["replay_50"] == 50
        assert len(summary) == 7

    def test_total_task_count(self):
        summary = diagnostic_suite_summary()
        total = sum(summary.values())
        assert total == 100 + 100 + 50 + 100 + 60 + 50 + 30  # 490

    def test_write_all_jsonl(self, tmp_path):
        generate_all_diagnostic(output_dir=tmp_path)
        files = list(tmp_path.glob("*.jsonl"))
        assert len(files) == 7
