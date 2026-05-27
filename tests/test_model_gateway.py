from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatCompletion, ChatMessage, ModelGateway, extract_json_object
from bagel.schemas.belief import BeliefCommit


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


def test_extract_json_object_from_reasoning_wrapper():
    assert extract_json_object("<think>x</think>\n{\"a\":1}") == '{"a":1}'


def test_gateway_complete_structured_with_provider():
    gateway = ModelGateway(providers={"minimax": FakeProvider()})
    config = ModelRoleConfig(provider="minimax", enabled=True, model="MiniMax-M2.7")
    belief, response = gateway.complete_structured("executor", config, [ChatMessage(role="user", content="x")], BeliefCommit)
    assert belief.claim == "f is wrong"
    assert response.provider == "minimax"
    assert response.token_in == 3
