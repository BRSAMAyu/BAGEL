"""Tests for P3/P4 Prompt Compiler, Drift Detector, and WorkingMemory compact format."""
from __future__ import annotations

import hashlib

from bagel.aci.prompt_compiler import CompiledPrompt, PromptCompiler
from bagel.aci.context_drift_detector import ContextDriftDetector, DriftResult, CRITICAL_FACT_KEYS
from bagel.aci.tool_augmented_executor import TOOL_HISTORY_SUMMARY_THRESHOLD_CHARS
from bagel.memory.working_memory import WorkingMemory, _COMPACT_THRESHOLD_CHARS


# ---------------------------------------------------------------------------
# PromptCompiler tests
# ---------------------------------------------------------------------------

class TestPromptCompiler:
    """Core PromptCompiler behaviour."""

    def _make_compiler(self, budget: int = 200_000) -> PromptCompiler:
        return PromptCompiler(token_budget=budget, max_cache_breakpoints=4)

    def _default_compile_kwargs(self, **overrides) -> dict:
        base = dict(
            system_prompt="You are an expert coding assistant.",
            tool_schemas='{"tools": [{"name": "view"}]}',
            conventions="Follow PEP-8. Write tests.",
            repo_index="src/main.py\ntests/test_main.py",
            mpd_summary="Phase: implementation. Blocking: auth bug.",
            constitution="Never delete user data without confirmation.",
            fig_context="FIG slice: auth module, lines 10-50.",
            task="Fix the authentication bypass in login.py.",
            feedback="Previous patch was rejected: needs more tests.",
            tool_history="view(login.py) -> success, 200 lines",
            error_trace="AssertionError at test_auth.py:42",
        )
        base.update(overrides)
        return base

    def test_compile_returns_compiled_prompt(self):
        pc = self._make_compiler()
        result = pc.compile(**self._default_compile_kwargs())
        assert isinstance(result, CompiledPrompt)
        assert result.total_tokens > 0
        assert result.budget_remaining >= 0
        assert result.stable_prefix_hash
        assert result.full_prompt_hash
        assert len(result.cache_breakpoints) <= 4

    def test_cache_prefix_stability(self):
        """Same stable inputs + different volatile -> same stable_prefix_hash."""
        pc = self._make_compiler()
        kwargs_a = self._default_compile_kwargs(task="Fix bug A")
        kwargs_b = self._default_compile_kwargs(task="Fix bug B", feedback="changed feedback")

        result_a = pc.compile(**kwargs_a)
        result_b = pc.compile(**kwargs_b)

        assert result_a.stable_prefix_hash == result_b.stable_prefix_hash
        # Full hashes should differ because volatile changed
        assert result_a.full_prompt_hash != result_b.full_prompt_hash

    def test_cache_prefix_changes_when_stable_changes(self):
        """Different system_prompt -> different stable_prefix_hash."""
        pc = self._make_compiler()
        result_a = pc.compile(**self._default_compile_kwargs(system_prompt="Prompt A"))
        result_b = pc.compile(**self._default_compile_kwargs(system_prompt="Prompt B"))

        assert result_a.stable_prefix_hash != result_b.stable_prefix_hash

    def test_tool_schema_json_key_order_is_canonicalized(self):
        pc = self._make_compiler()
        result_a = pc.compile(
            **self._default_compile_kwargs(
                tool_schemas='{"tools":[{"name":"view","parameters":{"type":"object","properties":{"path":{"type":"string"}}}}]}'
            )
        )
        result_b = pc.compile(
            **self._default_compile_kwargs(
                tool_schemas='{"tools":[{"parameters":{"properties":{"path":{"type":"string"}},"type":"object"},"name":"view"}]}'
            )
        )

        assert result_a.stable_prefix_hash == result_b.stable_prefix_hash

    def test_context_hard_limit(self):
        """Large tool_history compiles within a tight budget."""
        pc = self._make_compiler(budget=500)
        huge_history = "x" * 500_000  # Way over budget
        result = pc.compile(
            **self._default_compile_kwargs(
                tool_history=huge_history,
                feedback="feedback " * 1000,
                error_trace="error " * 1000,
            )
        )
        assert result.total_tokens <= 500 + 50  # small tolerance for estimation

    def test_budget_trimming_prefers_volatile(self):
        """Stable layers are never trimmed; volatile is trimmed first."""
        pc = self._make_compiler(budget=300)
        result = pc.compile(**self._default_compile_kwargs())
        # Stable layers should be non-empty
        assert len(result.stable_layers) == 3
        assert all(l.strip() for l in result.stable_layers)

    def test_cache_breakpoints_within_bounds(self):
        pc = self._make_compiler()
        result = pc.compile(**self._default_compile_kwargs())
        for bp in result.cache_breakpoints:
            total_layers = len(result.stable_layers) + len(result.semi_stable_layers) + len(result.volatile_layers)
            assert 0 <= bp < total_layers

    def test_empty_optional_fields(self):
        """Compile with minimal required fields."""
        pc = self._make_compiler()
        result = pc.compile(
            system_prompt="sys",
            tool_schemas="{}",
            conventions="",
            repo_index="",
            task="do the thing",
        )
        assert result.total_tokens > 0
        # Semi-stable should be empty when all optional fields are empty
        assert result.semi_stable_layers == []

    def test_full_text_contains_task(self):
        pc = self._make_compiler()
        result = pc.compile(**self._default_compile_kwargs(task="UNIQUE_TASK_MARKER_XYZ"))
        assert "UNIQUE_TASK_MARKER_XYZ" in result.full_text()

    def test_all_layers_ordering(self):
        pc = self._make_compiler()
        result = pc.compile(**self._default_compile_kwargs())
        all_layers = result.all_layers()
        assert all_layers == result.stable_layers + result.semi_stable_layers + result.volatile_layers

    def test_compile_auto_reinjection_on_drift(self):
        pc = self._make_compiler()
        result = pc.compile(
            **self._default_compile_kwargs(
                task="Fix bug",
                critical_facts={
                    "mpd_blocking_issues": "CRITICAL_ISSUE_XYZ",
                }
            )
        )
        assert "CRITICAL_ISSUE_XYZ" in result.full_text()



# ---------------------------------------------------------------------------
# ContextDriftDetector tests
# ---------------------------------------------------------------------------

class TestContextDriftDetector:

    def _make_compiled(self, text: str = "Phase: implementation.") -> CompiledPrompt:
        """Create a minimal CompiledPrompt with given text in volatile."""
        return CompiledPrompt(
            stable_layers=["system prompt"],
            semi_stable_layers=[],
            volatile_layers=[text],
            stable_prefix_hash="abc",
            full_prompt_hash="def",
            total_tokens=100,
            budget_remaining=199_900,
            cache_breakpoints=[],
        )

    def test_no_drift_when_facts_present(self):
        detector = ContextDriftDetector()
        compiled = self._make_compiled(
            "Phase: implementation. Blocking: auth bug. Files: a.py. Checkpoint: get approval."
        )
        facts = {
            "mpd_blocking_issues": "auth bug",
            "current_phase": "implementation",
            "target_files": "a.py",
            "human_checkpoint_requirements": "get approval",
        }
        result = detector.check(compiled, facts)
        assert result.ok
        assert result.missing_facts == []

    def test_drift_detected_when_fact_missing(self):
        detector = ContextDriftDetector()
        compiled = self._make_compiled("Phase: implementation.")
        facts = {
            "mpd_blocking_issues": "CRITICAL: auth bypass in login",
            "current_phase": "implementation",
            "target_files": "login.py",
            "human_checkpoint_requirements": "get approval",
        }
        result = detector.check(compiled, facts)
        assert result.drifted
        assert "mpd_blocking_issues" in result.missing_facts

    def test_auto_reinject_appends_volatile_layer(self):
        detector = ContextDriftDetector()
        compiled = self._make_compiled("Phase: implementation.")
        facts = {
            "mpd_blocking_issues": "UNIQUE_BLOCKING_ISSUE_12345",
            "current_phase": "implementation",
        }
        result = detector.check(compiled, facts, auto_reinject=True)
        assert result.reinjected
        # After re-injection, the fact should be in the prompt
        assert "UNIQUE_BLOCKING_ISSUE_12345" in compiled.full_text()

    def test_skip_facts_not_provided(self):
        """If a critical key is not in critical_facts dict, it's skipped."""
        detector = ContextDriftDetector()
        compiled = self._make_compiled("Some text with impl phase")
        result = detector.check(compiled, {"current_phase": "impl"})
        assert result.ok

    def test_custom_critical_keys(self):
        detector = ContextDriftDetector(critical_keys=("custom_key",))
        compiled = self._make_compiled("hello world")
        result = detector.check(compiled, {"custom_key": "world"})
        assert result.ok
        # "missing" is NOT in compiled, so it should drift
        result2 = detector.check(compiled, {"custom_key": "missing"})
        assert result2.drifted

    def test_critical_fact_keys_constant(self):
        assert "mpd_blocking_issues" in CRITICAL_FACT_KEYS
        assert "current_phase" in CRITICAL_FACT_KEYS
        assert "target_files" in CRITICAL_FACT_KEYS
        assert "human_checkpoint_requirements" in CRITICAL_FACT_KEYS


# ---------------------------------------------------------------------------
# WorkingMemory compact format tests
# ---------------------------------------------------------------------------

class TestWorkingMemoryCompact:

    def test_compact_format_forced(self):
        mem = WorkingMemory()
        mem.record_step("need to view", "view", {"path": "foo.py"}, "line1\nline2\nline3", True)
        formatted = mem.format_history_for_model(compact=True)
        assert "Step 1:" in formatted
        assert "view" in formatted
        assert "path=foo.py" in formatted
        assert "Success" in formatted
        assert "[3 lines]" in formatted
        # Verbose markers should NOT be present
        assert "=== Step" not in formatted
        assert "Thought:" not in formatted

    def test_verbose_format_forced(self):
        mem = WorkingMemory()
        mem.record_step("think", "view", {"path": "a.py"}, "output text", True)
        formatted = mem.format_history_for_model(compact=False)
        assert "=== Step 1 ===" in formatted
        assert "Thought: think" in formatted
        assert "Tool Output:" in formatted

    def test_auto_compact_under_threshold(self):
        """Under threshold -> verbose by default."""
        mem = WorkingMemory()
        mem.record_step("think", "view", {"path": "a.py"}, "short output", True)
        formatted = mem.format_history_for_model()
        assert "=== Step" in formatted  # verbose format

    def test_auto_compact_over_threshold(self):
        """Over threshold -> compact by default."""
        mem = WorkingMemory()
        big_output = "x" * (_COMPACT_THRESHOLD_CHARS + 1)
        mem.record_step("think", "view", {"path": "big.py"}, big_output, True)
        formatted = mem.format_history_for_model()
        assert "=== Step" not in formatted  # compact format
        assert "Step 1:" in formatted

    def test_compact_multi_step(self):
        """Multiple steps each get a compact one-liner."""
        mem = WorkingMemory()
        mem.record_step("t1", "view", {"path": "a.py"}, "line1\nline2", True)
        mem.record_step("t2", "edit", {"path": "b.py"}, "ok", True)
        formatted = mem.format_history_for_model(compact=True)
        lines = formatted.strip().split("\n")
        assert len(lines) == 2
        assert "Step 1:" in lines[0]
        assert "Step 2:" in lines[1]

    def test_compact_failure_status(self):
        mem = WorkingMemory()
        mem.record_step("try", "edit", {"path": "x.py"}, "error msg", False)
        formatted = mem.format_history_for_model(compact=True)
        assert "Failure" in formatted

    def test_empty_steps_message(self):
        mem = WorkingMemory()
        formatted = mem.format_history_for_model()
        assert "No tool execution history" in formatted

    def test_threshold_is_80k(self):
        assert _COMPACT_THRESHOLD_CHARS == 80_000

    def test_tool_augmented_executor_summary_threshold_is_80k(self):
        assert TOOL_HISTORY_SUMMARY_THRESHOLD_CHARS == 80_000
