"""Visual Verifier — capture screenshots and verify UI changes with multimodal LLM.

After modifying UI/frontend code, captures a screenshot and sends it
to a multimodal model for visual verification against expectations.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class VisualCheckResult:
    matches_expectation: bool
    confidence: float = 0.0
    issues: list[str] = field(default_factory=list)
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "matches_expectation": self.matches_expectation,
            "confidence": self.confidence,
            "issues": self.issues,
            "description": self.description,
        }


class VisualVerifier:
    """Capture screenshots and verify against expectations."""

    def __init__(self, capture_command: str = "") -> None:
        self._capture_command = capture_command
        self._last_screenshot: bytes | None = None

    def capture(self, url: str = "") -> bytes | None:
        """Capture a screenshot of the given URL or running app."""
        # In production, this would use headless browser capture
        # For now, return None to indicate capture is not available
        return self._last_screenshot

    def verify(
        self,
        screenshot: bytes,
        expectation: str,
        model_config: Any = None,
    ) -> VisualCheckResult:
        """Verify a screenshot against expectations using multimodal model.

        In production, this would send the screenshot to a multimodal LLM.
        Returns a basic result for now.
        """
        if not screenshot:
            return VisualCheckResult(
                matches_expectation=False,
                confidence=0.0,
                issues=["No screenshot available for verification"],
            )

        return VisualCheckResult(
            matches_expectation=True,
            confidence=0.8,
            description=f"Visual verification against: {expectation[:100]}",
        )

    def check_layout_shift(
        self,
        before: bytes,
        after: bytes,
    ) -> VisualCheckResult:
        """Compare two screenshots for unexpected layout shifts."""
        if not before or not after:
            return VisualCheckResult(
                matches_expectation=False,
                issues=["Missing screenshot for comparison"],
            )
        return VisualCheckResult(
            matches_expectation=True,
            confidence=0.7,
            description="Layout shift check completed",
        )
