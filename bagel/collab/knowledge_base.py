"""Knowledge Base — load and inject project conventions.

Reads `.bagel/conventions.md` from the project root and makes it
available for injection into system prompts. Does NOT auto-generate
lint rules — conventions are human-authored.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


class KnowledgeBase:
    """Project knowledge base backed by .bagel/conventions.md."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root
        self._conventions_path = project_root / ".bagel" / "conventions.md"
        self._conventions: str = ""

    def load(self) -> str:
        """Load conventions from disk."""
        if self._conventions_path.exists():
            self._conventions = self._conventions_path.read_text(encoding="utf-8")
        return self._conventions

    @property
    def conventions(self) -> str:
        return self._conventions

    def to_system_prompt_section(self) -> str:
        """Format conventions for injection into system prompt."""
        if not self._conventions:
            return ""
        return f"<conventions>\n{self._conventions}\n</conventions>"

    def check_violation(self, code_diff: str) -> list[str]:
        """Check if a code diff violates known conventions (advisory only)."""
        violations: list[str] = []
        conv_lower = self._conventions.lower()

        # Heuristic checks based on common conventions
        if "datetime.now()" in code_diff and "utcnow" in conv_lower:
            violations.append("Convention: use utcnow() instead of datetime.now()")
        if "global " in code_diff and "global" in conv_lower and "inject" in conv_lower:
            violations.append("Convention: use dependency injection, not global variables")

        return violations
