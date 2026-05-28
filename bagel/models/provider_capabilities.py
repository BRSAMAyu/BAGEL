"""Provider capability registry.

Declares which features each model provider supports so the gateway can
select the best available mechanism (e.g. native tool calling vs. text parsing).
"""
from __future__ import annotations

from typing import Any


PROVIDER_CAPABILITIES: dict[str, dict[str, bool]] = {
    "claude": {
        "structured_output": True,
        "native_tool_use": True,
        "prompt_caching": True,
        "streaming": True,
        "reasoning_budget": True,
        "token_counting": True,
    },
    "openai": {
        "structured_output": True,
        "native_tool_use": True,
        "prompt_caching": False,
        "streaming": True,
        "reasoning_budget": False,
        "token_counting": False,
    },
    "minimax": {
        "structured_output": False,
        "native_tool_use": False,
        "prompt_caching": False,
        "streaming": True,
        "reasoning_budget": False,
        "token_counting": False,
    },
    "glm": {
        "structured_output": False,
        "native_tool_use": False,
        "prompt_caching": False,
        "streaming": True,
        "reasoning_budget": False,
        "token_counting": False,
    },
    "ollama": {
        "structured_output": False,
        "native_tool_use": False,
        "prompt_caching": False,
        "streaming": True,
        "reasoning_budget": False,
        "token_counting": False,
    },
    "mock": {
        "structured_output": False,
        "native_tool_use": False,
        "prompt_caching": False,
        "streaming": False,
        "reasoning_budget": False,
        "token_counting": False,
    },
}


def get_capability(provider: str, capability: str) -> bool:
    """Return whether *provider* supports *capability*.

    Returns False for unknown providers or capabilities.
    """
    return PROVIDER_CAPABILITIES.get(provider, {}).get(capability, False)


def supports_native_tool_use(provider: str) -> bool:
    """Shorthand for checking native tool calling support."""
    return get_capability(provider, "native_tool_use")
