"""Tests for the context drift detector."""
import pytest

from bagel.aci.context_drift_detector import (
    ContextDriftDetector,
    DriftResult,
    CRITICAL_FACT_KEYS,
)
from bagel.aci.prompt_compiler import PromptCompiler


@pytest.fixture
def compiler():
    return PromptCompiler(token_budget=10_000)


@pytest.fixture
def detector():
    return ContextDriftDetector()


def _compile_with_facts(compiler, **facts):
    """Helper to compile a prompt with given critical facts in the task."""
    task_parts = []
    for k, v in facts.items():
        if v:
            task_parts.append(f"{k}: {v}")
    task = "\n".join(task_parts) if task_parts else "do something"
    return compiler.compile(
        system_prompt="You are BAGEL.",
        tool_schemas='{"tools": []}',
        conventions="Follow PEP 8.",
        repo_index="src/main.py",
        task=task,
    )


class TestDriftResult:
    def test_ok_when_not_drifted(self):
        result = DriftResult(drifted=False)
        assert result.ok

    def test_not_ok_when_drifted(self):
        result = DriftResult(drifted=True, missing_facts=["current_phase"])
        assert not result.ok

    def test_defaults(self):
        result = DriftResult(drifted=False)
        assert not result.drifted
        assert result.missing_facts == []
        assert not result.reinjected


class TestCriticalFactKeys:
    def test_standard_keys(self):
        assert "current_phase" in CRITICAL_FACT_KEYS
        assert "target_files" in CRITICAL_FACT_KEYS
        assert "mpd_blocking_issues" in CRITICAL_FACT_KEYS
        assert "human_checkpoint_requirements" in CRITICAL_FACT_KEYS


class TestContextDriftDetector:
    def test_no_drift_when_all_facts_present(self, compiler, detector):
        compiled = _compile_with_facts(
            compiler,
            mpd_blocking_issues="auth bug in line 42",
            current_phase="implementation",
            target_files="src/auth.py",
            human_checkpoint_requirements="approval needed",
        )
        result = detector.check(compiled, {
            "mpd_blocking_issues": "auth bug in line 42",
            "current_phase": "implementation",
            "target_files": "src/auth.py",
            "human_checkpoint_requirements": "approval needed",
        })
        assert result.ok
        assert not result.drifted

    def test_drift_when_fact_missing(self, compiler, detector):
        compiled = _compile_with_facts(
            compiler,
            mpd_blocking_issues="auth bug",
        )
        result = detector.check(compiled, {
            "mpd_blocking_issues": "auth bug",
            "current_phase": "implementation",
        })
        assert result.drifted
        assert "current_phase" in result.missing_facts

    def test_skips_facts_not_provided(self, compiler, detector):
        compiled = _compile_with_facts(
            compiler,
            current_phase="planning",
        )
        result = detector.check(compiled, {
            "current_phase": "planning",
            # mpd_blocking_issues not provided — should not cause drift
        })
        assert result.ok

    def test_auto_reinject(self, compiler, detector):
        compiled = _compile_with_facts(
            compiler,
            mpd_blocking_issues="auth bug",
        )
        result = detector.check(
            compiled,
            {
                "mpd_blocking_issues": "auth bug",
                "current_phase": "implementation",
            },
            auto_reinject=True,
        )
        assert result.reinjected
        assert result.ok  # After reinjection, drift is resolved
        # The missing fact should now be in volatile layers
        volatile_text = "\n".join(compiled.volatile_layers)
        assert "current_phase" in volatile_text
        assert "implementation" in volatile_text

    def test_reinject_deduplicates(self, compiler, detector):
        compiled = _compile_with_facts(
            compiler,
            mpd_blocking_issues="auth bug",
        )
        facts = {
            "mpd_blocking_issues": "auth bug",
            "current_phase": "implementation",
        }
        # First reinjection
        detector.check(compiled, facts, auto_reinject=True)
        initial_layers = len(compiled.volatile_layers)
        # Second reinjection — should not add duplicate layer
        result = detector.check(compiled, facts, auto_reinject=True)
        assert result.ok
        assert len(compiled.volatile_layers) == initial_layers

    def test_custom_critical_keys(self, compiler):
        detector = ContextDriftDetector(critical_keys=("custom_key",))
        compiled = _compile_with_facts(compiler, custom_key="my value")
        result = detector.check(compiled, {"custom_key": "my value"})
        assert result.ok

    def test_custom_keys_drift(self, compiler):
        detector = ContextDriftDetector(critical_keys=("custom_key",))
        compiled = _compile_with_facts(compiler, other_key="something else")
        result = detector.check(compiled, {"custom_key": "expected value"})
        assert result.drifted
        assert "custom_key" in result.missing_facts
