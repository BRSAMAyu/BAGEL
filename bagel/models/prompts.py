from __future__ import annotations

from bagel.core.hashing import sha256_text
from bagel.models.gateway import COUNTERFACTUAL_PRIMING_TEMPLATE, ROLE_DEFAULT_PROMPTS
from bagel.schemas.base import StrictBaseModel


class PromptTemplateRecord(StrictBaseModel):
    name: str
    version: str
    sha256: str


class PromptRegistry:
    """Legacy prompt registry that returns versioned template records.

    New code should prefer ``bagel.models.gateway.PromptRegistry`` which
    supports incremental registration and hash-based snapshots.
    """

    def snapshot(self) -> list[PromptTemplateRecord]:
        # Lazy import to avoid circular dependency with bagel.agents.model_executor
        from bagel.agents.model_executor import EXECUTOR_SYSTEM

        templates: dict[str, tuple[str, str]] = {
            "executor_system": ("v1", EXECUTOR_SYSTEM),
            "counterfactual_priming": ("v1", COUNTERFACTUAL_PRIMING_TEMPLATE),
        }
        for role, prompt in sorted(ROLE_DEFAULT_PROMPTS.items()):
            templates[role] = ("v1", prompt)
        return [
            PromptTemplateRecord(name=name, version=version, sha256=sha256_text(text))
            for name, (version, text) in sorted(templates.items())
        ]


def prompt_registry_snapshot() -> list[dict]:
    return [item.model_dump(mode="json") for item in PromptRegistry().snapshot()]
