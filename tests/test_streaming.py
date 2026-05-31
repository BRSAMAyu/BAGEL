"""Tests for the streaming module (SSE parsing and delta collection)."""
import json

import pytest

from bagel.models.streaming import StreamDelta, parse_sse_stream, collect_stream_to_text


def _sse_lines(*data_lines: str) -> list[bytes]:
    """Build SSE-formatted lines."""
    result = []
    for line in data_lines:
        result.append(f"data: {line}\n\n".encode("utf-8"))
    return result


class TestSSEParser:
    def test_single_chunk(self):
        chunk = json.dumps({"choices": [{"delta": {"content": "Hello"}, "finish_reason": None}]})
        lines = _sse_lines(chunk)
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) == 1
        assert deltas[0].text == "Hello"

    def test_multiple_chunks(self):
        chunks = [
            json.dumps({"choices": [{"delta": {"content": "Hello"}}]}),
            json.dumps({"choices": [{"delta": {"content": " world"}}]}),
            json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
        ]
        lines = _sse_lines(*chunks)
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) == 3
        assert deltas[0].text == "Hello"
        assert deltas[1].text == " world"
        assert deltas[2].finish_reason == "stop"

    def test_done_marker(self):
        chunks = [
            json.dumps({"choices": [{"delta": {"content": "Hi"}}]}),
        ]
        lines = _sse_lines(*chunks) + [b"data: [DONE]\n\n"]
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) >= 1
        assert deltas[0].text == "Hi"

    def test_model_id_extraction(self):
        chunk = json.dumps({"model": "gpt-4o", "choices": [{"delta": {"content": "x"}}]})
        lines = _sse_lines(chunk)
        deltas = list(parse_sse_stream(iter(lines), model_id=""))
        assert deltas[0].model_id == "gpt-4o"

    def test_empty_lines_skipped(self):
        chunk = json.dumps({"choices": [{"delta": {"content": "ok"}}]})
        lines = [b"\n", b"", f"data: {chunk}\n\n".encode(), b"\n"]
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) == 1

    def test_corrupt_json_skipped(self):
        chunks = [
            "not json",
            json.dumps({"choices": [{"delta": {"content": "ok"}}]}),
        ]
        lines = _sse_lines(*chunks)
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) == 1
        assert deltas[0].text == "ok"

    def test_reasoning_content(self):
        chunk = json.dumps({"choices": [{"delta": {"reasoning_content": "thinking..."}}]})
        lines = _sse_lines(chunk)
        deltas = list(parse_sse_stream(iter(lines)))
        assert deltas[0].thinking == "thinking..."

    def test_usage_extraction(self):
        chunk = json.dumps({
            "choices": [{"delta": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        })
        lines = _sse_lines(chunk)
        deltas = list(parse_sse_stream(iter(lines)))
        assert deltas[0].token_in == 10
        assert deltas[0].token_out == 5

    def test_empty_choices_skipped(self):
        chunk = json.dumps({"choices": []})
        lines = _sse_lines(chunk)
        deltas = list(parse_sse_stream(iter(lines)))
        assert len(deltas) == 0


class TestCollectStream:
    def test_collect_text(self):
        deltas = (d for d in [
            StreamDelta(text="Hello "),
            StreamDelta(text="world"),
            StreamDelta(finish_reason="stop"),
        ])
        text, thinking, last = collect_stream_to_text(deltas)
        assert text == "Hello world"
        assert thinking == ""
        assert last.finish_reason == "stop"

    def test_collect_thinking(self):
        deltas = (d for d in [
            StreamDelta(thinking="Let me think..."),
            StreamDelta(text="Answer"),
        ])
        text, thinking, last = collect_stream_to_text(deltas)
        assert text == "Answer"
        assert thinking == "Let me think..."

    def test_empty_stream(self):
        deltas = (d for d in [])
        text, thinking, last = collect_stream_to_text(deltas)
        assert text == ""
        assert thinking == ""


class TestStreamDelta:
    def test_defaults(self):
        delta = StreamDelta()
        assert delta.text == ""
        assert delta.thinking == ""
        assert delta.model_id == ""
        assert delta.finish_reason == ""

    def test_custom_values(self):
        delta = StreamDelta(text="hello", model_id="gpt-4o", finish_reason="stop")
        assert delta.text == "hello"
        assert delta.model_id == "gpt-4o"
