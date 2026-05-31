"""Tests for the production-grade context compaction system.

Covers all 6 compaction levels plus integrity verification.
"""
import pytest

from bagel.runtime.compaction import (
    CompactionLevel,
    ContextCompactor,
    CompactionResult,
    StubSummarizer,
    estimate_tokens,
    estimate_messages_tokens,
    is_constraint_message,
    is_decision_message,
    is_error_message,
    is_read_only_tool,
    trim_tool_outputs,
    snip_history,
    microcompact,
    llm_summarize,
    fig_frontier_collapse,
    mpd_compact,
    verify_integrity,
    TOOL_OUTPUT_MAX_CHARS,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _msg(role: str, content: str, **kw) -> dict:
    return {"role": role, "content": content, **kw}


def _user(content: str) -> dict:
    return _msg("user", content)


def _assistant(content: str) -> dict:
    return _msg("assistant", content)


def _tool(content: str, name: str = "view") -> dict:
    return _msg("tool", content, name=name)


def _system(content: str) -> dict:
    return _msg("system", content)


def _large_tool_output(n_lines: int = 200, prefix: str = "") -> str:
    """Generate a large tool output for testing."""
    lines = [f"{prefix}line {i}: " + "x" * 20 for i in range(n_lines)]
    return "\n".join(lines)


def _base_conversation(n_turns: int = 10) -> list[dict]:
    """Create a multi-turn conversation for testing."""
    msgs = [_system("You are a helpful assistant.")]
    for i in range(n_turns):
        msgs.append(_user(f"User message {i}"))
        msgs.append(_assistant(f"Assistant response {i}"))
        msgs.append(_tool(f"Tool output {i}", name="view"))
    return msgs


# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------

class TestTokenEstimation:
    def test_empty_string(self):
        assert estimate_tokens("") == 0

    def test_ascii_text(self):
        result = estimate_tokens("Hello world, this is a test")
        assert result > 0

    def test_cjk_text(self):
        result = estimate_tokens("你好世界这是一个测试")
        assert result > 0

    def test_messages_tokens(self):
        msgs = [_user("Hello"), _assistant("World")]
        result = estimate_messages_tokens(msgs)
        assert result > 0

    def test_multimodal_content(self):
        msgs = [{"role": "user", "content": [{"type": "text", "text": "Hello"}]}]
        result = estimate_messages_tokens(msgs)
        assert result > 0


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------

class TestClassification:
    def test_constraint_message_upper(self):
        assert is_constraint_message(_user("IMPORTANT: do this"))

    def test_constraint_message_must(self):
        assert is_constraint_message(_user("You MUST preserve this"))

    def test_constraint_message_never(self):
        assert is_constraint_message(_user("NEVER delete this"))

    def test_non_constraint(self):
        assert not is_constraint_message(_user("Hello, how are you?"))

    def test_decision_message(self):
        assert is_decision_message(_assistant("I decided to use React"))

    def test_non_decision(self):
        assert not is_decision_message(_assistant("Here is the code"))

    def test_error_message(self):
        assert is_error_message(_tool("Error: file not found"))

    def test_non_error(self):
        assert not is_error_message(_tool("File contents here"))

    def test_read_only_tools(self):
        assert is_read_only_tool("view")
        assert is_read_only_tool("search_dir")
        assert is_read_only_tool("grep")
        assert not is_read_only_tool("str_replace")
        assert not is_read_only_tool("run_command")
        assert not is_read_only_tool(None)


# ---------------------------------------------------------------------------
# Level 1: Tool output trim
# ---------------------------------------------------------------------------

class TestTrimToolOutputs:
    def test_small_output_unchanged(self):
        msgs = [_tool("short output")]
        result = trim_tool_outputs(msgs)
        assert result[0]["content"] == "short output"

    def test_large_output_trimmed(self):
        large = _large_tool_output(200)
        msgs = [_tool(large)]
        result = trim_tool_outputs(msgs)
        assert len(result[0]["content"]) < len(large)
        assert "<compact" in result[0]["content"]

    def test_preserves_non_tool_messages(self):
        msgs = [_user("hello"), _assistant("world")]
        result = trim_tool_outputs(msgs)
        assert result == msgs

    def test_test_results_detected(self):
        output = "\n".join(["test_a PASS", "test_b FAIL", "test_c PASS"] + ["x" * 100] * 100)
        msgs = [_tool(output)]
        result = trim_tool_outputs(msgs)
        assert "Test results:" in result[0]["content"]
        assert "2 passed" in result[0]["content"]
        assert "1 failed" in result[0]["content"]

    def test_file_listing_detected(self):
        output = "\n".join([f"  src/module{i}.py" for i in range(20)] + ["x" * 100] * 100)
        msgs = [_tool(output)]
        result = trim_tool_outputs(msgs)
        assert "File listing:" in result[0]["content"]

    def test_stack_trace_detected(self):
        output = "Traceback (most recent call last):\n  File 'test.py', line 1\n" + "x" * 5000
        msgs = [_tool(output)]
        result = trim_tool_outputs(msgs)
        assert "Stack trace" in result[0]["content"]

    def test_preserves_role(self):
        large = _large_tool_output(200)
        msgs = [_tool(large, name="bash")]
        result = trim_tool_outputs(msgs)
        assert result[0]["role"] == "tool"
        assert result[0]["name"] == "bash"


# ---------------------------------------------------------------------------
# Level 2: History snip
# ---------------------------------------------------------------------------

class TestHistorySnip:
    def test_short_conversation_unchanged(self):
        msgs = [_system("sys"), _user("hi"), _assistant("hello")]
        result = snip_history(msgs)
        assert len(result) == 3

    def test_preserves_system_prompt(self):
        msgs = _base_conversation(10)
        result = snip_history(msgs)
        assert result[0]["role"] == "system"

    def test_preserves_last_turns(self):
        msgs = _base_conversation(10)
        result = snip_history(msgs)
        # Last 3 user messages should be preserved
        user_msgs = [m for m in result if m.get("role") == "user"]
        assert len(user_msgs) >= 3

    def test_compacts_middle(self):
        msgs = _base_conversation(20)
        result = snip_history(msgs)
        # Should be shorter than original
        assert len(result) < len(msgs)
        # Should contain compacted marker
        compact_markers = [m for m in result if "compact" in m.get("content", "")]
        assert len(compact_markers) >= 1

    def test_preserves_constraints_in_middle(self):
        msgs = [_system("sys")] + [
            _user("normal message"),
            _assistant("response"),
            _user("IMPORTANT: never delete this constraint"),
            _assistant("ok"),
        ] * 5
        result = snip_history(msgs)
        constraint_msgs = [m for m in result if "IMPORTANT" in m.get("content", "")]
        assert len(constraint_msgs) >= 1

    def test_preserves_error_messages(self):
        msgs = [_system("sys")] + [
            _user("message"),
            _assistant("response"),
            _tool("Error: test failed"),
        ] * 5
        result = snip_history(msgs)
        error_msgs = [m for m in result if "Error" in m.get("content", "")]
        assert len(error_msgs) >= 1

    def test_preserves_decision_messages(self):
        msgs = [_system("sys")] + [
            _user("what approach?"),
            _assistant("I decided to use approach A"),
        ] * 5
        result = snip_history(msgs)
        decision_msgs = [m for m in result if "decided" in m.get("content", "")]
        assert len(decision_msgs) >= 1


# ---------------------------------------------------------------------------
# Level 3: Microcompact
# ---------------------------------------------------------------------------

class TestMicrocompact:
    def test_short_sequence_unchanged(self):
        msgs = [_tool("output 1", name="view"), _tool("output 2", name="view")]
        result = microcompact(msgs)
        assert len(result) == 2

    def test_batch_read_tools_compacted(self):
        msgs = [_tool(f"file content {i}", name="view") for i in range(7)]
        result = microcompact(msgs)
        assert len(result) < len(msgs)
        assert any("<microcompact>" in m.get("content", "") for m in result)

    def test_mixed_tools_not_compacted(self):
        msgs = [
            _tool("read output 1", name="view"),
            _tool("command output", name="bash"),
            _tool("read output 2", name="view"),
        ]
        result = microcompact(msgs)
        assert len(result) == 3  # different tools, no batching

    def test_write_tools_not_compacted(self):
        msgs = [_tool(f"edited {i}", name="str_replace") for i in range(7)]
        result = microcompact(msgs)
        assert len(result) == 7  # write tools should not be microcompacted

    def test_preserves_non_tool_messages(self):
        msgs = [
            _user("question"),
            _tool("output 1", name="view"),
            _tool("output 2", name="view"),
            _assistant("answer"),
        ]
        result = microcompact(msgs)
        user_msgs = [m for m in result if m.get("role") == "user"]
        assert len(user_msgs) == 1


# ---------------------------------------------------------------------------
# Level 4: LLM Summarization
# ---------------------------------------------------------------------------

class TestLLMSummarize:
    def test_short_conversation_unchanged(self):
        msgs = [_system("sys"), _user("hi"), _assistant("hello")]
        result = llm_summarize(msgs)
        assert len(result) <= len(msgs) + 1  # may add summary message

    def test_produces_summary_message(self):
        msgs = _base_conversation(10)
        result = llm_summarize(msgs, summarizer=StubSummarizer())
        summary_msgs = [m for m in result if "<context_summary>" in m.get("content", "")]
        assert len(summary_msgs) >= 1

    def test_preserves_last_turns(self):
        msgs = _base_conversation(10)
        result = llm_summarize(msgs, summarizer=StubSummarizer())
        # Last user message should be preserved
        last_users = [m for m in result if m.get("role") == "user"]
        assert len(last_users) >= 3

    def test_preserves_system_prompt(self):
        msgs = _base_conversation(10)
        result = llm_summarize(msgs, summarizer=StubSummarizer())
        assert result[0]["role"] == "system"


# ---------------------------------------------------------------------------
# Level 5: FIG frontier collapse
# ---------------------------------------------------------------------------

class TestFIGFrontierCollapse:
    def test_no_fig_is_noop(self):
        msgs = _base_conversation(5)
        result = fig_frontier_collapse(msgs, fig=None)
        assert result == msgs

    def test_with_fig_injects_frontier(self):
        class FakeFIG:
            def get_beliefs(self):
                return []
            def get_frontier(self):
                return []
        msgs = _base_conversation(5)
        result = fig_frontier_collapse(msgs, fig=FakeFIG())
        frontier_msgs = [m for m in result if "<fig_frontier>" in m.get("content", "")]
        assert len(frontier_msgs) >= 1

    def test_fig_with_beliefs(self):
        class FakeBelief:
            def __init__(self):
                self.id = "b1"
                self.belief_id = "b1"
                self.claim = "The bug is in parser.py"
                self.status = "open"

        class FakeFIG:
            def get_beliefs(self):
                return [FakeBelief()]
            def get_frontier(self):
                return [FakeBelief()]
            def get_actions(self):
                return []
            def get_feedbacks(self):
                return []
        msgs = _base_conversation(5)
        result = fig_frontier_collapse(msgs, fig=FakeFIG())
        frontier = [m for m in result if "<fig_frontier>" in m.get("content", "")]
        assert len(frontier) >= 1
        assert "b1" in frontier[0]["content"]

    def test_replaces_existing_frontier(self):
        class FakeFIG:
            def get_frontier(self):
                return []
        msgs = [_system("sys"), _system("<fig_frontier>old</fig_frontier>"), _user("hi")]
        result = fig_frontier_collapse(msgs, fig=FakeFIG())
        frontier_msgs = [m for m in result if "<fig_frontier>" in m.get("content", "")]
        assert len(frontier_msgs) == 1  # replaced, not duplicated


# ---------------------------------------------------------------------------
# Level 6: MPD compact
# ---------------------------------------------------------------------------

class TestMPDCompact:
    def test_no_mpd_is_noop(self):
        msgs = _base_conversation(5)
        result = mpd_compact(msgs, mpd_state=None)
        assert result == msgs

    def test_with_mpd_injects_summary(self):
        class FakeMPD:
            current_phase = "implementation"
            milestones = []
            risks = []
        msgs = _base_conversation(5)
        result = mpd_compact(msgs, mpd_state=FakeMPD())
        mpd_msgs = [m for m in result if "<mpd_state>" in m.get("content", "")]
        assert len(mpd_msgs) >= 1
        assert "implementation" in mpd_msgs[0]["content"]

    def test_mpd_with_milestones(self):
        class FakeMilestone:
            status = "completed"
            name = "Setup project"
        class FakeMPD:
            current_phase = "testing"
            milestones = [FakeMilestone()]
            risks = []
        msgs = _base_conversation(5)
        result = mpd_compact(msgs, mpd_state=FakeMPD())
        mpd_content = [m for m in result if "<mpd_state>" in m.get("content", "")]
        assert any("1 completed" in m["content"] for m in mpd_content)

    def test_replaces_existing_mpd(self):
        class FakeMPD:
            current_phase = "done"
            milestones = []
            risks = []
        msgs = [_system("sys"), _system("<mpd_state>old</mpd_state>"), _user("hi")]
        result = mpd_compact(msgs, mpd_state=FakeMPD())
        mpd_msgs = [m for m in result if "<mpd_state>" in m.get("content", "")]
        assert len(mpd_msgs) == 1


# ---------------------------------------------------------------------------
# Integrity verification
# ---------------------------------------------------------------------------

class TestIntegrityVerification:
    def test_valid_compression(self):
        original = [_system("sys"), _user("IMPORTANT: do X"), _assistant("ok")]
        compacted = list(original)
        ok, issues = verify_integrity(original, compacted)
        assert ok
        assert len(issues) == 0

    def test_lost_system_prompt(self):
        original = [_system("sys"), _user("hi")]
        compacted = [_user("hi")]
        ok, issues = verify_integrity(original, compacted)
        assert not ok
        assert any("System prompt" in i for i in issues)

    def test_lost_constraint(self):
        original = [_system("sys"), _user("IMPORTANT: keep this"), _user("next")]
        compacted = [_system("sys"), _user("next")]
        ok, issues = verify_integrity(original, compacted)
        assert not ok
        assert any("constraint" in i.lower() for i in issues)

    def test_last_user_message_changed(self):
        original = [_system("sys"), _user("hello")]
        compacted = [_system("sys"), _user("hi")]
        ok, issues = verify_integrity(original, compacted)
        assert not ok
        assert any("Last user" in i for i in issues)

    def test_empty_message_detected(self):
        original = [_system("sys"), _user("hi")]
        compacted = [_system("sys"), _user("hi"), _assistant("")]
        ok, issues = verify_integrity(original, compacted)
        assert not ok


# ---------------------------------------------------------------------------
# ContextCompactor integration
# ---------------------------------------------------------------------------

class TestContextCompactor:
    def test_no_compression_needed(self):
        msgs = [_system("sys"), _user("hi"), _assistant("hello")]
        compactor = ContextCompactor()
        result_msgs, result = compactor.compact(msgs, max_tokens=10000)
        assert len(result_msgs) > 0
        assert result.original_tokens > 0
        assert CompactionLevel.TOOL_OUTPUT_TRIM in result.levels_applied

    def test_multi_level_compression(self):
        # Create a large conversation that needs multiple levels
        msgs = [_system("sys")]
        for i in range(50):
            msgs.append(_user(f"User message {i} with details"))
            msgs.append(_assistant(f"Response {i}"))
            msgs.append(_tool(_large_tool_output(100), name="view"))
        compactor = ContextCompactor()
        result_msgs, result = compactor.compact(msgs, max_tokens=500)
        assert result.compression_ratio < 1.0
        assert len(result.levels_applied) >= 2

    def test_event_emission(self):
        emitted = []
        def callback(event):
            emitted.append(event)
        msgs = _base_conversation(10)
        # Force compression by setting low budget
        large = _large_tool_output(200)
        msgs.append(_tool(large, name="view"))
        compactor = ContextCompactor()
        compactor.compact(
            msgs, max_tokens=100,
            run_id="r1", turn_id="t1",
            event_callback=callback,
        )
        assert len(emitted) >= 1
        assert emitted[0].type == "ContextCompacted"
        assert emitted[0].run_id == "r1"

    def test_with_fig_and_mpd(self):
        class FakeFIG:
            def get_frontier(self):
                return []
            def get_beliefs(self):
                return []
            def get_actions(self):
                return []
            def get_feedbacks(self):
                return []
        class FakeMPD:
            current_phase = "test"
            milestones = []
            risks = []
        msgs = _base_conversation(20)
        # Add large outputs to force deeper compression
        for i in range(10):
            msgs.append(_tool(_large_tool_output(150), name="view"))
        compactor = ContextCompactor()
        result_msgs, result = compactor.compact(
            msgs, fig=FakeFIG(), mpd_state=FakeMPD(),
            max_tokens=300,
        )
        assert len(result.levels_applied) >= 3
        assert result.elapsed_ms >= 0

    def test_preserves_constraints_through_compression(self):
        msgs = [_system("sys")]
        msgs.append(_user("IMPORTANT: Never modify the database schema"))
        for i in range(30):
            msgs.append(_user(f"Regular message {i}"))
            msgs.append(_assistant(f"Response {i}"))
            msgs.append(_tool(_large_tool_output(100), name="view"))
        compactor = ContextCompactor()
        result_msgs, result = compactor.compact(msgs, max_tokens=500)
        # Constraint should be preserved
        all_content = " ".join(m.get("content", "") for m in result_msgs)
        assert "IMPORTANT" in all_content or "Never modify" in all_content

    def test_compression_result_fields(self):
        msgs = _base_conversation(5)
        compactor = ContextCompactor()
        result_msgs, result = compactor.compact(msgs, max_tokens=10000)
        assert result.original_tokens > 0
        assert result.compacted_tokens > 0
        assert 0 < result.compression_ratio <= 1.0
        assert len(result.levels_applied) >= 1
        assert isinstance(result.preserved_items, list)
        assert isinstance(result.integrity_ok, bool)


# ---------------------------------------------------------------------------
# StubSummarizer
# ---------------------------------------------------------------------------

class TestStubSummarizer:
    def test_extracts_user_messages(self):
        msgs = [_user("Hello world"), _assistant("Hi"), _user("Do something")]
        summarizer = StubSummarizer()
        result = summarizer.summarize(msgs, 2000)
        assert "Hello world" in result

    def test_extracts_file_references(self):
        msgs = [_user("Read main.py"), _tool("file contents", name="view")]
        summarizer = StubSummarizer()
        result = summarizer.summarize(msgs, 2000)
        assert "main.py" in result

    def test_extracts_errors(self):
        msgs = [_tool("Error: file not found", name="view")]
        summarizer = StubSummarizer()
        result = summarizer.summarize(msgs, 2000)
        assert "Error" in result

    def test_empty_messages(self):
        summarizer = StubSummarizer()
        result = summarizer.summarize([], 2000)
        assert result  # Should produce something
