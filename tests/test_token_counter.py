"""Tests for bagel.utils.token_counter — P0 unified token counting."""
from __future__ import annotations

import math

from bagel.utils.token_counter import TokenCounter, count_tokens, chars_to_tokens, tokens_to_chars


class TestTokenCounter:
    def test_empty_string(self):
        assert count_tokens("") == 0

    def test_none_model_fallback(self):
        count = count_tokens("Hello world, this is a test.", model_id=None)
        assert count > 0

    def test_char_ratio_fallback(self):
        tc = TokenCounter()
        text = "The quick brown fox jumps over the lazy dog."
        count = tc.count(text)
        expected = math.ceil(len(text) / tc.FALLBACK_CHARS_PER_TOKEN)
        assert count == expected

    def test_cjk_content_uses_lower_ratio(self):
        tc = TokenCounter()
        cjk = "这是一个测试用例" * 10
        count = tc.count(cjk)
        # CJK should produce more tokens than the default ratio would
        default_ratio_count = math.ceil(len(cjk) / tc.FALLBACK_CHARS_PER_TOKEN)
        assert count >= default_ratio_count

    def test_chars_to_tokens(self):
        tc = TokenCounter()
        assert tc.chars_to_tokens(0) == 0
        assert tc.chars_to_tokens(30) == math.ceil(30 / tc.FALLBACK_CHARS_PER_TOKEN)

    def test_tokens_to_chars_round_trip(self):
        tc = TokenCounter()
        tokens = 100
        chars = tc.tokens_to_chars(tokens)
        assert chars > 0

    def test_count_messages(self):
        tc = TokenCounter()
        messages = [
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Hello"},
        ]
        total = tc.count_messages(messages)
        assert total > 0

    def test_count_messages_with_list_content(self):
        tc = TokenCounter()
        messages = [
            {"role": "assistant", "content": [
                {"type": "text", "text": "Here is some code"},
            ]},
        ]
        total = tc.count_messages(messages)
        assert total > 0

    def test_non_openai_model_skips_tiktoken(self):
        tc = TokenCounter()
        count = tc.count("Hello world", model_id="claude-sonnet-4-6")
        assert count > 0

    def test_custom_chars_per_token(self):
        tc = TokenCounter(default_chars_per_token=2.0)
        text = "abcdefgh"
        count = tc.count(text)
        assert count == 4  # ceil(8 / 2.0)

    def test_module_convenience_functions(self):
        assert count_tokens("test") > 0
        assert chars_to_tokens(100) > 0
        assert tokens_to_chars(100) > 0
