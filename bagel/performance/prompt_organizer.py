"""Prompt Cache optimization — organize prompts for maximum API-side KV cache hits.

Provider-side prompt caching (Anthropic Prompt Caching, Google Context Caching)
works by matching unchanged prompt prefixes. By organizing prompts from stable
to volatile, we maximize cache hit rates and reduce token costs by 50-90%.
"""
from __future__ import annotations

from bagel.models.gateway import ChatMessage


class PromptOrganizer:
    """Organize prompt messages to maximize provider-side cache hits.

    Layout (stable → volatile):
    1. System prompt (never changes within a run)
    2. Project index / conventions (changes slowly)
    3. Task context / decision journal (changes per iteration)
    4. User request / current action (changes every step)
    """

    def organize(
        self,
        system_prompt: str,
        project_context: str = "",
        task_context: str = "",
        user_request: str = "",
    ) -> list[ChatMessage]:
        messages = []

        # L1: Stable system prompt — always cached
        if system_prompt:
            messages.append(ChatMessage(role="system", content=system_prompt))

        # L2: Project-level context — rarely changes
        if project_context:
            messages.append(ChatMessage(
                role="system",
                content=f"<project_context>\n{project_context}\n</project_context>",
            ))

        # L3: Task-specific context — changes per iteration
        if task_context:
            messages.append(ChatMessage(
                role="system",
                content=f"<task_context>\n{task_context}\n</task_context>",
            ))

        # L4: Current user request — changes every step
        if user_request:
            messages.append(ChatMessage(role="user", content=user_request))

        return messages
