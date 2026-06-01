"""Tests for P5: Model Gateway Hardening — retry, cost guard, capabilities, pricing."""
from __future__ import annotations

import json
import time
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bagel.config.loader import ModelRoleConfig
from bagel.models.cost_guard import CostAction, CostExceededError, CostGuard
from bagel.models.gateway import (
    ChatCompletion,
    ChatMessage,
    ModelGateway,
    ModelResponse,
    MockProvider,
    _load_pricing_from_yaml,
    load_pricing_table,
)
from bagel.models.provider_capabilities import (
    PROVIDER_CAPABILITIES,
    get_capability,
    get_provider_metadata,
    supports_native_tool_use,
)
from bagel.models.tool_call_adapter import ToolCallAdapter
from bagel.schemas.belief import BeliefCommit


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _config(**overrides) -> ModelRoleConfig:
    defaults = dict(provider="mock", enabled=True, model="mock")
    defaults.update(overrides)
    return ModelRoleConfig(**defaults)


class _FlakyProvider:
    """Provider that raises HTTP errors then succeeds."""

    provider_name = "mock"

    def __init__(self, errors_before_success: int, error_code: int = 429) -> None:
        self._errors = errors_before_success
        self._error_code = error_code
        self._call_count = 0

    def chat(self, messages, config):
        self._call_count += 1
        if self._call_count <= self._errors:
            http_err = urllib.error.HTTPError(
                url="http://test",
                code=self._error_code,
                msg="Too Many Requests",
                hdrs=None,
                fp=None,
            )
            raise RuntimeError(f"API HTTP {self._error_code}: rate limited") from http_err
        return ChatCompletion(
            content='{"identity":{"target_object":"t","causal_role":"bug","supported_action_fingerprint":"p"},"claim":"ok","evidence_refs":[],"falsification_condition":"none"}',
            raw_response={"mock": True},
            model_id=config.model,
            usage={"prompt_tokens": 10, "completion_tokens": 20},
        )


class _SuccessProvider:
    """Provider that always succeeds."""

    provider_name = "mock"

    def chat(self, messages, config):
        return ChatCompletion(
            content='{"identity":{"target_object":"t","causal_role":"bug","supported_action_fingerprint":"p"},"claim":"ok","evidence_refs":[],"falsification_condition":"none"}',
            raw_response={"mock": True},
            model_id=config.model,
            usage={"prompt_tokens": 10, "completion_tokens": 20},
        )


class _CachedUsageProvider:
    provider_name = "mock"

    def chat(self, messages, config):
        return ChatCompletion(
            content='{"identity":{"target_object":"t","causal_role":"bug","supported_action_fingerprint":"p"},"claim":"ok","evidence_refs":[],"falsification_condition":"none"}',
            raw_response={"mock": True},
            model_id=config.model,
            usage={
                "prompt_tokens": 1_000_000,
                "completion_tokens": 0,
                "cache_creation_input_tokens": 250_000,
                "cache_read_input_tokens": 500_000,
            },
        )


class _NativeToolProvider:
    provider_name = "openai"

    def chat(self, messages, config):
        raise AssertionError("native tool path should call chat_with_tools")

    def chat_with_tools(self, messages, config, tools):
        return ChatCompletion(
            content="",
            raw_response={"mock": True},
            model_id=config.model,
            usage={"prompt_tokens": 10, "completion_tokens": 1},
            tool_calls=[
                {
                    "function": {
                        "name": "view",
                        "arguments": '{"path": "a.py"}',
                    }
                }
            ],
        )


# ---------------------------------------------------------------------------
# 429 retry test
# ---------------------------------------------------------------------------

def test_429_retry_then_success():
    """Gateway retries on 429 and eventually succeeds."""
    provider = _FlakyProvider(errors_before_success=2, error_code=429)
    gateway = ModelGateway(
        providers={"mock": provider},
        cost_guard=CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0),
    )
    config = _config()

    # Patch time.sleep to avoid actual waits
    with patch("bagel.models.gateway.time.sleep"):
        belief, response = gateway.complete_structured(
            "executor", config,
            [ChatMessage(role="user", content="test")],
            BeliefCommit,
        )

    assert belief.claim == "ok"
    assert response.http_retries == 2


def test_429_retry_exhausted():
    """Gateway raises after exhausting retries on persistent 429."""
    provider = _FlakyProvider(errors_before_success=10, error_code=429)
    gateway = ModelGateway(
        providers={"mock": provider},
        cost_guard=CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0),
    )
    config = _config()

    with patch("bagel.models.gateway.time.sleep"):
        with pytest.raises(RuntimeError, match="429"):
            gateway.complete_structured(
                "executor", config,
                [ChatMessage(role="user", content="test")],
                BeliefCommit,
            )


# ---------------------------------------------------------------------------
# 5xx retry test
# ---------------------------------------------------------------------------

def test_5xx_retry_then_success():
    """Gateway retries on 5xx and eventually succeeds."""
    provider = _FlakyProvider(errors_before_success=1, error_code=503)
    gateway = ModelGateway(
        providers={"mock": provider},
        cost_guard=CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0),
    )
    config = _config()

    with patch("bagel.models.gateway.time.sleep"):
        belief, response = gateway.complete_structured(
            "executor", config,
            [ChatMessage(role="user", content="test")],
            BeliefCommit,
        )

    assert belief.claim == "ok"
    assert response.http_retries == 1


def test_5xx_retry_exhausted():
    """Gateway raises after exhausting retries on persistent 5xx."""
    provider = _FlakyProvider(errors_before_success=10, error_code=500)
    gateway = ModelGateway(
        providers={"mock": provider},
        cost_guard=CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0),
    )
    config = _config()

    with patch("bagel.models.gateway.time.sleep"):
        with pytest.raises(RuntimeError, match="500"):
            gateway.complete_structured(
                "executor", config,
                [ChatMessage(role="user", content="test")],
                BeliefCommit,
            )


# ---------------------------------------------------------------------------
# CostGuard: spike detection
# ---------------------------------------------------------------------------

def test_cost_guard_spike_detection():
    """CostGuard returns WARN when a call is spike_ratio times the rolling average."""
    guard = CostGuard(
        per_call_max_usd=100.0,
        per_phase_max_usd=1000.0,
        per_run_max_usd=10000.0,
        spike_ratio=3.0,
        spike_window=10,
    )
    # Record several normal-cost calls
    for _ in range(5):
        guard.record(0.10)

    # A call costing > 3x the rolling average (0.10) = 0.30 -> should trigger WARN
    assert guard.check(0.50) == CostAction.WARN
    # A normal call should still be ALLOW
    assert guard.check(0.10) == CostAction.ALLOW


def test_gateway_records_cache_metrics_and_discounted_cost():
    gateway = ModelGateway(
        providers={"mock": _CachedUsageProvider()},
        cost_guard=CostGuard(per_call_max_usd=10.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0),
    )
    config = _config(model="claude-sonnet-4-6", max_completion_tokens=1)

    belief, response = gateway.complete_structured(
        "executor",
        config,
        [ChatMessage(role="user", content="test")],
        BeliefCommit,
    )

    assert belief.claim == "ok"
    assert response.cache_creation_input_tokens == 250_000
    assert response.cache_read_input_tokens == 500_000
    assert response.cost_usd == pytest.approx(1.65)
    assert gateway.ledger.entries[-1]["cache_read_input_tokens"] == 500_000


def test_gateway_native_tool_call_uses_provider_tool_transport():
    gateway = ModelGateway(providers={"openai": _NativeToolProvider()})
    config = ModelRoleConfig(provider="openai", model="gpt-4o", enabled=True)

    decision, response = gateway.complete_tool_call(
        "executor",
        config,
        [ChatMessage(role="user", content="inspect")],
        [{"name": "view", "description": "view file", "parameters": {"type": "object"}}],
    )

    assert decision == {"thought": "native tool call: view", "tool": "view", "args": {"path": "a.py"}}
    assert response.parsed["tool"] == "view"


def test_gateway_native_tool_call_respects_cost_guard():
    gateway = ModelGateway(
        providers={"openai": _NativeToolProvider()},
        cost_guard=CostGuard(per_call_max_usd=0.000001, per_phase_max_usd=1.0, per_run_max_usd=1.0),
    )
    config = ModelRoleConfig(provider="openai", model="gpt-4o", enabled=True, max_completion_tokens=10_000)

    with pytest.raises(CostExceededError, match="blocked tool call"):
        gateway.complete_tool_call(
            "executor",
            config,
            [ChatMessage(role="user", content="inspect")],
            [{"name": "view", "description": "view file", "parameters": {"type": "object"}}],
        )


def test_cost_guard_no_spike_on_empty_history():
    """CostGuard returns ALLOW when there is no history (no baseline for spike)."""
    guard = CostGuard(spike_ratio=3.0)
    assert guard.check(100.0) == CostAction.BLOCK  # exceeds per_call_max_usd=2.0

    guard2 = CostGuard(per_call_max_usd=1000.0, per_phase_max_usd=100000.0, per_run_max_usd=1000000.0)
    assert guard2.check(0.50) == CostAction.ALLOW  # no history, no spike baseline


def test_cost_guard_suppresses_tiny_spike_noise():
    guard = CostGuard(spike_ratio=3.0, min_spike_warn_usd=0.01)
    for _ in range(5):
        guard.record(0.00001)

    assert guard.check(0.0005) == CostAction.ALLOW


# ---------------------------------------------------------------------------
# CostGuard: BLOCK
# ---------------------------------------------------------------------------

def test_cost_guard_block_per_call():
    """CostGuard blocks calls exceeding per_call_max_usd."""
    guard = CostGuard(
        per_call_max_usd=0.01,
        per_phase_max_usd=1000.0,
        per_run_max_usd=10000.0,
    )
    assert guard.check(0.50) == CostAction.BLOCK


def test_cost_guard_block_per_phase():
    """CostGuard blocks when phase budget would be exceeded."""
    guard = CostGuard(
        per_call_max_usd=100.0,
        per_phase_max_usd=0.10,
        per_run_max_usd=10000.0,
    )
    guard.record(0.08)
    assert guard.check(0.05) == CostAction.BLOCK


def test_cost_guard_block_per_run():
    """CostGuard blocks when run budget would be exceeded."""
    guard = CostGuard(
        per_call_max_usd=100.0,
        per_phase_max_usd=1000.0,
        per_run_max_usd=0.10,
    )
    guard.record(0.08)
    assert guard.check(0.05) == CostAction.BLOCK


# ---------------------------------------------------------------------------
# CostGuard: integrated with gateway
# ---------------------------------------------------------------------------

def test_gateway_blocks_on_cost_guard():
    """Gateway raises CostExceededError when CostGuard blocks."""
    guard = CostGuard(per_call_max_usd=0.0001, per_phase_max_usd=100.0, per_run_max_usd=1000.0)
    # Use a model not in the pricing table -> defaults to input=1.0, output=5.0
    gateway = ModelGateway(
        providers={"mock": _SuccessProvider()},
        cost_guard=guard,
    )
    config = _config(model="expensive-model", max_completion_tokens=100000)

    with pytest.raises(CostExceededError):
        gateway.complete_structured(
            "executor", config,
            [ChatMessage(role="user", content="test")],
            BeliefCommit,
        )


def test_gateway_records_cost_in_guard():
    """Gateway records actual cost in CostGuard after a successful call."""
    guard = CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0)
    gateway = ModelGateway(
        providers={"mock": _SuccessProvider()},
        cost_guard=guard,
    )
    # Use a model with non-zero pricing so cost gets recorded
    config = _config(model="gpt-4o")

    gateway.complete_structured(
        "executor", config,
        [ChatMessage(role="user", content="test")],
        BeliefCommit,
    )

    # Guard should have recorded the call's cost (gpt-4o has non-zero pricing)
    assert guard.run_spend > 0
    assert guard.phase_spend > 0
    assert len(guard._history) == 1


# ---------------------------------------------------------------------------
# Provider capabilities lookup
# ---------------------------------------------------------------------------

def test_provider_capabilities_claude():
    assert get_capability("claude", "native_tool_use") is True
    assert get_capability("claude", "prompt_caching") is True
    assert get_capability("claude", "structured_output") is True


def test_provider_capabilities_openai():
    assert get_capability("openai", "native_tool_use") is True
    assert get_capability("openai", "prompt_caching") is False


def test_provider_capabilities_minimax():
    assert get_capability("minimax", "native_tool_use") is False
    assert get_capability("minimax", "structured_output") is False


def test_provider_capabilities_unknown():
    assert get_capability("unknown_provider", "native_tool_use") is False
    assert get_capability("claude", "nonexistent_capability") is False


def test_supports_native_tool_use():
    assert supports_native_tool_use("claude") is True
    assert supports_native_tool_use("openai") is True
    assert supports_native_tool_use("minimax") is False
    assert supports_native_tool_use("mock") is False


def test_provider_metadata():
    md = get_provider_metadata("openai")
    assert md["backend"] == "openai_chat_completions"
    assert md["tool_call_protocol"] == "native"


# ---------------------------------------------------------------------------
# ToolCallAdapter: native vs fallback
# ---------------------------------------------------------------------------

def test_tool_call_adapter_native_unsupported_fallback():
    """When provider doesn't support native tool use, falls back to text parsing."""
    adapter = ToolCallAdapter("minimax")
    assert adapter.uses_native is False

    text = '{"thought": "I should view the file", "tool": "view", "args": {"path": "src/main.py"}}'
    result = adapter.parse(text)
    assert result["tool"] == "view"
    assert result["args"]["path"] == "src/main.py"


def test_tool_call_adapter_native_openai():
    """When provider supports native tool use, parses native tool calls."""
    adapter = ToolCallAdapter("openai")
    assert adapter.uses_native is True

    tool_calls = [
        {
            "function": {
                "name": "view",
                "arguments": '{"path": "src/main.py"}',
            }
        }
    ]
    result = adapter.parse("", tool_calls=tool_calls)
    assert result["tool"] == "view"
    assert result["args"]["path"] == "src/main.py"


def test_tool_call_adapter_native_anthropic():
    """Parse Anthropic-style tool_use blocks."""
    adapter = ToolCallAdapter("claude")
    assert adapter.uses_native is True

    tool_calls = [
        {
            "type": "tool_use",
            "name": "edit",
            "input": {"path": "src/app.py", "content": "print('hello')"},
        }
    ]
    result = adapter.parse("", tool_calls=tool_calls)
    assert result["tool"] == "edit"
    assert result["args"]["path"] == "src/app.py"


def test_tool_call_adapter_native_no_calls():
    """Native provider with empty tool_calls returns finish."""
    adapter = ToolCallAdapter("openai")
    result = adapter.parse("", tool_calls=[])
    assert result["tool"] == "finish"


def test_tool_call_adapter_text_with_wrapper():
    """Text parsing handles conversational wrapper around JSON."""
    adapter = ToolCallAdapter("minimax")
    text = 'Here is my decision:\n```json\n{"thought": "check tests", "tool": "run_tests", "args": {}}\n```'
    result = adapter.parse(text)
    assert result["tool"] == "run_tests"
    assert result["thought"] == "check tests"


def test_tool_call_adapter_text_unparseable():
    """Text parsing with unparseable text returns finish."""
    adapter = ToolCallAdapter("minimax")
    result = adapter.parse("I cannot determine the next step.")
    assert result["tool"] == "finish"


# ---------------------------------------------------------------------------
# Pricing YAML loading
# ---------------------------------------------------------------------------

def test_load_pricing_from_yaml_success(tmp_path):
    """YAML pricing file loads correctly."""
    yaml_content = """
models:
  test-model:
    input_per_million: 5.0
    output_per_million: 25.0
    cached_input_per_million: 0.50
    last_updated: "2026-05-01"
"""
    yaml_file = tmp_path / "pricing.yaml"
    yaml_file.write_text(yaml_content)

    table = _load_pricing_from_yaml(yaml_file)
    assert table is not None
    assert "test-model" in table
    assert table["test-model"]["input"] == 5.0
    assert table["test-model"]["output"] == 25.0


def test_load_pricing_from_yaml_missing_file(tmp_path):
    """Returns None when file does not exist."""
    table = _load_pricing_from_yaml(tmp_path / "nonexistent.yaml")
    assert table is None


def test_load_pricing_from_yaml_invalid_content(tmp_path):
    """Returns None for invalid YAML content."""
    yaml_file = tmp_path / "pricing.yaml"
    yaml_file.write_text("not a valid pricing file")
    table = _load_pricing_from_yaml(yaml_file)
    assert table is None


def test_load_pricing_table_fallback():
    """load_pricing_table falls back to PRICING_TABLE when YAML unavailable."""
    # Temporarily point to a nonexistent path
    import bagel.models.gateway as gw
    original = gw._PRICING_YAML_PATH
    gw._PRICING_YAML_PATH = Path("/nonexistent/pricing.yaml")
    try:
        table = load_pricing_table()
        assert "mock" in table
        assert "gpt-4o" in table
    finally:
        gw._PRICING_YAML_PATH = original


def test_load_pricing_from_yaml_stale_warning(tmp_path, caplog):
    """Warns when pricing data is older than 90 days."""
    import logging
    yaml_content = """
models:
  old-model:
    input_per_million: 1.0
    output_per_million: 5.0
    last_updated: "2025-01-01"
"""
    yaml_file = tmp_path / "pricing.yaml"
    yaml_file.write_text(yaml_content)

    with caplog.at_level(logging.WARNING, logger="bagel.models.gateway"):
        table = _load_pricing_from_yaml(yaml_file)

    assert table is not None
    assert "old-model" in table
    # Should have logged a stale warning
    assert any("days old" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# ModelResponse http_retries field
# ---------------------------------------------------------------------------

def test_model_response_http_retries_default():
    """ModelResponse defaults http_retries to 0."""
    resp = ModelResponse(
        role="executor",
        model_id="mock",
        prompt_hash="abc",
        output_hash="def",
        parsed={},
        raw_text="hello",
    )
    assert resp.http_retries == 0


def test_model_response_http_retries_set():
    """ModelResponse http_retries can be set."""
    resp = ModelResponse(
        role="executor",
        model_id="mock",
        prompt_hash="abc",
        output_hash="def",
        parsed={},
        raw_text="hello",
        http_retries=3,
    )
    assert resp.http_retries == 3


# ---------------------------------------------------------------------------
# Reset phase
# ---------------------------------------------------------------------------

def test_cost_guard_reset_phase():
    """reset_phase zeroes the phase accumulator but keeps run total."""
    guard = CostGuard(per_call_max_usd=100.0, per_phase_max_usd=1000.0, per_run_max_usd=10000.0)
    guard.record(5.0)
    assert guard.phase_spend == 5.0
    assert guard.run_spend == 5.0

    guard.reset_phase()
    assert guard.phase_spend == 0.0
    assert guard.run_spend == 5.0  # run total preserved
