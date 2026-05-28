"""Tool Call Adapter — translates native tool_use/function_calling into StepDecision.

Checks provider capabilities: if native_tool_use is supported, parses the
structured tool call response.  Otherwise falls back to JSON-in-text parsing
(the existing StepDecision approach).
"""
from __future__ import annotations

import json
import logging
from typing import Any

from bagel.models.provider_capabilities import supports_native_tool_use

logger = logging.getLogger(__name__)


class ToolCallAdapter:
    """Translates provider-specific tool call output into a uniform dict.

    The internal representation is always a dict matching the StepDecision
    schema: {"thought": str, "tool": str, "args": dict}.
    """

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name
        self._native_supported = supports_native_tool_use(provider_name)

    @property
    def uses_native(self) -> bool:
        return self._native_supported

    def parse(self, raw_output: str, tool_calls: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Parse model output into StepDecision-compatible dict.

        Parameters
        ----------
        raw_output:
            The text content from the model response.
        tool_calls:
            Optional list of native tool call objects from the provider
            response (e.g. OpenAI function_calling or Anthropic tool_use
            blocks).  Only used when the provider supports native tool use.

        Returns
        -------
        dict with keys "thought", "tool", "args".
        """
        if self._native_supported and tool_calls:
            return self._parse_native(tool_calls)
        return self._parse_text(raw_output)

    def _parse_native(self, tool_calls: list[dict[str, Any]]) -> dict[str, Any]:
        """Parse native tool call blocks into StepDecision dict."""
        if not tool_calls:
            return {"thought": "", "tool": "finish", "args": {}}
        first = tool_calls[0]

        # OpenAI-style function calling
        func = first.get("function")
        if func:
            name = func.get("name", "unknown")
            try:
                args = json.loads(func.get("arguments", "{}"))
            except json.JSONDecodeError:
                args = {"_raw_arguments": func.get("arguments", "")}
            return {"thought": f"native tool call: {name}", "tool": name, "args": args}

        # Anthropic-style tool_use block
        if first.get("type") == "tool_use":
            name = first.get("name", "unknown")
            return {
                "thought": f"native tool call: {name}",
                "tool": name,
                "args": first.get("input", {}),
            }

        # Fallback: unknown format
        return {"thought": "", "tool": "finish", "args": {}}

    def _parse_text(self, text: str) -> dict[str, Any]:
        """Fallback: extract StepDecision JSON from text output."""
        try:
            # Try direct JSON parse first
            data = json.loads(text)
            if isinstance(data, dict) and "tool" in data:
                return {
                    "thought": data.get("thought", ""),
                    "tool": data["tool"],
                    "args": data.get("args", {}),
                }
        except json.JSONDecodeError:
            pass

        # Try to extract JSON object from surrounding text
        from bagel.models.gateway import extract_json_object
        try:
            json_text = extract_json_object(text)
            data = json.loads(json_text)
            return {
                "thought": data.get("thought", ""),
                "tool": data["tool"],
                "args": data.get("args", {}),
            }
        except (ValueError, json.JSONDecodeError, KeyError):
            logger.warning("ToolCallAdapter: failed to parse StepDecision from text, returning finish")
            return {"thought": text[:200], "tool": "finish", "args": {}}
