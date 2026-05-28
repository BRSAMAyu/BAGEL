from __future__ import annotations

from typing import Any


class ContextManager:
    """Manages token context windows and budget allocations across iteration phases."""

    def __init__(self, max_context_tokens: int = 8000) -> None:
        self.max_tokens = max_context_tokens
        self.file_cache: dict[str, str] = {}
        self.findings: list[str] = []
        self.error_history: list[dict[str, Any]] = []

    def record_finding(self, text: str) -> None:
        """Record a key finding, automatically deduplicating."""
        if text not in self.findings:
            self.findings.append(text)

    def record_error(self, error_dict: dict[str, Any]) -> None:
        """Record a structured error trace summary."""
        self.error_history.append(error_dict)
        if len(self.error_history) > 5:
            # Drop older errors to prevent context drift/leakage
            self.error_history.pop(0)

    def get_context_for_model(self, phase: str) -> str:
        """Returns compressed, phase-specific token context.

        Phases:
        - localization: repo map structure and keyword searches
        - belief_proposal: error details and file anchors
        - patch_generation: precise code block windows and current active beliefs
        - verification: test outcomes and revision graphs
        """
        sections = []

        if phase == "localization":
            sections.append("=== PHASE: LOCALIZATION ===")
            sections.append("Findings so far:")
            sections.extend(f"- {f}" for f in self.findings)
            # Up to 3000 chars/tokens
            context = "\n".join(sections)
            return context[:3000]

        elif phase == "belief_proposal":
            sections.append("=== PHASE: BELIEF PROPOSAL ===")
            sections.append("Historical error traces:")
            for idx, err in enumerate(self.error_history):
                sections.append(f"Error {idx+1}: {err.get('message', 'Unknown')}")
                if "file" in err:
                    sections.append(f"  File: {err['file']} at line {err.get('line')}")
            context = "\n".join(sections)
            return context[:2000]

        elif phase == "patch_generation":
            sections.append("=== PHASE: PATCH GENERATION ===")
            sections.append("Key findings & landmarks:")
            sections.extend(f"- {f}" for f in self.findings)
            sections.append("\nActive focus files loaded in cache:")
            for path, content in self.file_cache.items():
                sections.append(f"--- File: {path} (cached snapshot) ---")
                sections.append(content[:1500])  # limit each cached file size
            context = "\n".join(sections)
            return context[:4000]

        else:  # verification or general
            sections.append("=== PHASE: VERIFICATION ===")
            sections.append("Recent run result status:")
            if self.error_history:
                sections.append(f"Last error: {self.error_history[-1].get('message', 'None')}")
            context = "\n".join(sections)
            return context[:2000]
