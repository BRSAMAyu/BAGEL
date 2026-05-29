"""Native renderer detection and Python fallback.

If bagel_native (Rust extension) is available, use it for animation and rendering.
Otherwise, fall back to pure Python implementations using Rich.
"""
from __future__ import annotations

try:
    import bagel_native
    # Verify it's the real Rust extension, not an empty namespace package
    if not hasattr(bagel_native, "AnimationEngine"):
        raise ImportError("bagel_native is not the Rust extension")
    HAS_NATIVE = True
except (ImportError, AttributeError):
    bagel_native = None  # type: ignore[assignment]
    HAS_NATIVE = False


# ---------------------------------------------------------------------------
# Animation fallback (pure Python)
# ---------------------------------------------------------------------------

_SPINNER_DOTS = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
_SPINNER_LINE = ["-", "\\", "|", "/"]
_SPINNER_ARC = ["◜", "◠", "◝", "◞", "◡", "◟"]
_SPINNER_PULSE = ["○", "◐", "◑", "●"]

import math
import time


def spinner_frame(elapsed_ms: int, variant: str = "dots") -> str:
    if HAS_NATIVE:
        return bagel_native.AnimationEngine().spinner_frame(elapsed_ms, variant)
    frames = {
        "dots": _SPINNER_DOTS,
        "line": _SPINNER_LINE,
        "arc": _SPINNER_ARC,
        "pulse": _SPINNER_PULSE,
    }.get(variant, _SPINNER_DOTS)
    idx = (elapsed_ms // 80) % len(frames)
    return frames[idx]


def progress_bar(fraction: float, width: int = 20, style: str = "filled") -> str:
    if HAS_NATIVE:
        return bagel_native.AnimationEngine().progress_bar(fraction, width, style)
    fraction = max(0.0, min(1.0, fraction))
    filled = int(fraction * width)
    empty = width - filled
    if style == "filled":
        return f"[{'█' * filled}{'░' * empty}]"
    elif style == "minimal":
        return f"[{'=' * filled}{'>' if empty > 0 else ''}{' ' * max(0, empty - 1)}]"
    else:
        return f"[{'█' * filled}{'░' * empty}]"


def pulse_alpha(elapsed_ms: int, period_ms: int = 2000) -> float:
    if HAS_NATIVE:
        return bagel_native.AnimationEngine().pulse_alpha(elapsed_ms, period_ms)
    t = (elapsed_ms % period_ms) / period_ms
    return 0.5 + 0.5 * math.sin(t * 2 * math.pi)


def sparkline(values: list[float], width: int = 20) -> str:
    if HAS_NATIVE:
        return bagel_native.AnimationEngine().sparkline(values, width)
    if not values or width == 0:
        return ""
    max_v = max(values)
    min_v = min(values)
    rng = max(max_v - min_v, 0.001)
    # Simple braille approximation
    chars = ["▁", "▂", "▃", "▄", "▅", "▆", "▇", "█"]
    step = max(1, len(values) // width)
    result = []
    for i in range(0, min(len(values), width)):
        idx = min(i * step, len(values) - 1)
        v = values[idx]
        ci = int((v - min_v) / rng * (len(chars) - 1))
        result.append(chars[ci])
    return "".join(result)


# ---------------------------------------------------------------------------
# Diff renderer fallback
# ---------------------------------------------------------------------------

class DiffRenderer:
    """Structured diff with per-hunk accept/reject. Uses native if available."""

    def __init__(self) -> None:
        self._native = bagel_native.DiffRenderer() if HAS_NATIVE else None
        self._hunks: list[dict] = []

    def parse(self, diff_text: str) -> int:
        if self._native:
            return self._native.parse(diff_text)
        # Fallback: basic hunk counting
        count = 0
        for line in diff_text.splitlines():
            if line.startswith("@@"):
                count += 1
        self._hunks = [{"index": i, "accepted": None} for i in range(count)]
        return count

    def accept_hunk(self, index: int) -> None:
        if self._native:
            return self._native.accept_hunk(index)
        if 0 <= index < len(self._hunks):
            self._hunks[index]["accepted"] = True

    def reject_hunk(self, index: int) -> None:
        if self._native:
            return self._native.reject_hunk(index)
        if 0 <= index < len(self._hunks):
            self._hunks[index]["accepted"] = False

    def render_accepted(self) -> str:
        if self._native:
            return self._native.render_accepted()
        return ""


# ---------------------------------------------------------------------------
# Pattern matcher fallback
# ---------------------------------------------------------------------------

class PatternMatcher:
    """High-speed permission pattern matching. Uses native if available."""

    def __init__(self, rules: list[dict] | None = None) -> None:
        self._native = None
        if HAS_NATIVE and rules:
            try:
                native_rules = []
                for r in rules:
                    nr = bagel_native.PermissionRule(
                        tool=r.get("tool", "*"),
                        pattern=r.get("pattern", "**"),
                        action=r.get("action", "ask"),
                    )
                    native_rules.append(nr)
                self._native = bagel_native.PatternMatcher(native_rules)
            except Exception:
                self._native = None
        self._rules = rules or []

    def verify(self, tool: str, path: str) -> str:
        if self._native:
            return self._native.verify(tool, path)
        # Fallback: proper path + tool matching
        import fnmatch
        for rule in self._rules:
            r_tool = rule.get("tool", "*")
            r_pattern = rule.get("pattern", "**")
            r_action = rule.get("action", "ask")
            # Check tool match
            if r_tool not in ("*", "**") and not fnmatch.fnmatch(tool, r_tool):
                continue
            # Check path match
            if r_pattern not in ("*", "**") and not fnmatch.fnmatch(path, r_pattern):
                continue
            return r_action
        return "ask"
