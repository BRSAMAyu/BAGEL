from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage, ModelGateway, extract_json_object
from bagel.schemas.belief import BeliefCommit
import pytest
import threading


class FakeProvider:
    provider_name = "minimax"

    def chat(self, messages, config):
        return ChatCompletion(
            content="""<think>hidden</think>
{"identity":{"target_object":"mod:f","causal_role":"bug","supported_action_fingerprint":"patch f"},"claim":"f is wrong","evidence_refs":["t"],"falsification_condition":"probe f"}""",
            raw_response={"usage": {"prompt_tokens": 3, "completion_tokens": 9}},
            model_id=config.model,
            usage={"prompt_tokens": 3, "completion_tokens": 9},
        )


class FailingProvider:
    provider_name = "minimax"
    allowed_model = "MiniMax-M2.7"

    def chat(self, messages, config):
        raise RuntimeError("primary unavailable")


class FallbackProvider(FakeProvider):
    provider_name = "fallback"
    allowed_model = "fallback-model"


class CountingProvider(FakeProvider):
    provider_name = "minimax"
    allowed_model = "MiniMax-M2.7"

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages, config):
        self.calls += 1
        return super().chat(messages, config)


def test_extract_json_object_from_reasoning_wrapper():
    assert extract_json_object("<think>x</think>\n{\"a\":1}") == '{"a":1}'


def test_gateway_complete_structured_with_provider():
    gateway = ModelGateway(providers={"minimax": FakeProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")
    belief, response = gateway.complete_structured("executor", config, [ChatMessage(role="user", content="x")], BeliefCommit)
    assert belief.claim == "f is wrong"
    assert response.provider == "minimax"
    assert response.token_in == 3


def test_pre_sampling_truncation_and_overflow():
    gateway = ModelGateway(providers={"minimax": FakeProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")
    
    system_msg = ChatMessage(role="system", content="System instruction")
    messages = [system_msg]
    for i in range(10):
        messages.append(ChatMessage(role="user", content="A" * 15000))
        
    belief, response = gateway.complete_structured("executor", config, messages, BeliefCommit)
    assert belief.claim == "f is wrong"
    
    huge_system_messages = [ChatMessage(role="system", content="A" * 500000)]
    from bagel.models.gateway import ContextOverflowError
    with pytest.raises(ContextOverflowError):
        gateway.complete_structured("executor", config, huge_system_messages, BeliefCommit)


def test_complete_with_fallback_preserves_primary_error_without_fallback():
    gateway = ModelGateway(providers={"minimax": FailingProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    with pytest.raises(RuntimeError, match="primary unavailable"):
        gateway.complete_with_fallback("executor", config, [ChatMessage(role="user", content="x")], BeliefCommit)


def test_complete_with_fallback_uses_configured_backup_model():
    gateway = ModelGateway(
        providers={
            "minimax": FailingProvider(),
            "fallback": FallbackProvider(),
        }
    )
    gateway.set_fallback_models({"MiniMax-M2.7": "fallback-model"})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    belief, response = gateway.complete_with_fallback(
        "executor",
        config,
        [ChatMessage(role="user", content="x")],
        BeliefCommit,
    )

    assert belief.claim == "f is wrong"
    assert response.model_id == "fallback-model"
    assert response.provider == "fallback"


def test_gateway_stream_method_falls_back_to_non_streaming():
    gateway = ModelGateway(providers={"minimax": FakeProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    deltas = list(gateway.stream([ChatMessage(role="user", content="x")], config))

    assert deltas
    assert deltas[0].text
    assert deltas[-1].finish_reason == "stop"


def test_gateway_response_contains_unified_provenance():
    gateway = ModelGateway(providers={"minimax": FakeProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    _, response = gateway.complete_structured(
        "executor",
        config,
        [ChatMessage(role="user", content="x")],
        BeliefCommit,
    )

    assert response.provenance["backend"] == "openai_compatible_chat"
    assert response.provenance["retry"]["http_retries"] >= 0
    assert response.provenance["fallback"]["used"] is False
    assert response.provenance["cost"]["cost_usd"] == response.cost_usd
    assert response.provenance["terminal_reason"] == "completed"


def test_gateway_fallback_marks_provenance():
    gateway = ModelGateway(
        providers={
            "minimax": FailingProvider(),
            "fallback": FallbackProvider(),
        }
    )
    gateway.set_fallback_models({"MiniMax-M2.7": "fallback-model"})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    _, response = gateway.complete_with_fallback(
        "executor",
        config,
        [ChatMessage(role="user", content="x")],
        BeliefCommit,
    )

    assert response.provenance["fallback"]["used"] is True
    assert response.provenance["fallback"]["original_model"] == "MiniMax-M2.7"
    assert response.provenance["fallback"]["active_model"] == "fallback-model"


def test_gateway_emits_model_call_events():
    events = []
    gateway = ModelGateway(providers={"minimax": FakeProvider()}, on_event=events.append)
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    gateway.complete_structured(
        "executor",
        config,
        [ChatMessage(role="user", content="x")],
        BeliefCommit,
    )

    types = [getattr(event, "type", "") for event in events]
    assert "ModelCallStarted" in types
    assert "ModelCallFinished" in types


def test_gateway_releases_provider_semaphore_after_success():
    provider = CountingProvider()
    gateway = ModelGateway(providers={"minimax": provider})
    gateway._default_concurrency = 1
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")

    gateway.complete_structured(
        "executor",
        config,
        [ChatMessage(role="user", content="x")],
        BeliefCommit,
    )

    result_box: list[object] = []
    error_box: list[BaseException] = []

    def _second_call() -> None:
        try:
            result_box.append(
                gateway.complete_structured(
                    "executor",
                    config,
                    [ChatMessage(role="user", content="x")],
                    BeliefCommit,
                )
            )
        except BaseException as exc:
            error_box.append(exc)

    thread = threading.Thread(target=_second_call)
    thread.start()
    thread.join(timeout=1.0)

    assert not thread.is_alive(), "second successful call blocked on leaked provider semaphore"
    assert not error_box
    assert result_box
    assert provider.calls == 2
