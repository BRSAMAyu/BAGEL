"""Tests for bagel.cli.render — Python fallback layer for Rust native rendering."""
from __future__ import annotations

from bagel.cli.render import (
    HAS_NATIVE,
    DiffRenderer,
    PatternMatcher,
    progress_bar,
    pulse_alpha,
    sparkline,
    spinner_frame,
)


def test_spinner_frame():
    frame = spinner_frame(0, "dots")
    assert isinstance(frame, str)
    assert len(frame) > 0

    frame2 = spinner_frame(500, "line")
    assert isinstance(frame2, str)

    frame3 = spinner_frame(0, "unknown_variant")
    assert isinstance(frame3, str)


def test_progress_bar():
    bar = progress_bar(0.5, 10, "filled")
    assert "█" in bar
    assert "░" in bar

    bar_zero = progress_bar(0.0, 10, "filled")
    assert bar_zero == "[░░░░░░░░░░]"

    bar_full = progress_bar(1.0, 10, "filled")
    assert bar_full == "[██████████]"

    bar_clamped = progress_bar(1.5, 10, "filled")
    assert bar_clamped == "[██████████]"


def test_pulse_alpha():
    v = pulse_alpha(0, 1000)
    assert 0.0 <= v <= 1.0

    v2 = pulse_alpha(500, 1000)
    assert 0.0 <= v2 <= 1.0


def test_sparkline():
    values = [0.1, 0.3, 0.5, 0.8, 1.0, 0.7, 0.4, 0.2]
    spark = sparkline(values, 8)
    assert isinstance(spark, str)
    assert len(spark) > 0

    empty = sparkline([], 10)
    assert empty == ""


def test_diff_renderer():
    diff = """diff --git a/file.py b/file.py
--- a/file.py
+++ b/file.py
@@ -1,3 +1,4 @@
 line1
-old
+new
+extra
 line3
@@ -10,2 +10,2 @@
-old2
+new2
"""
    d = DiffRenderer()
    count = d.parse(diff)
    assert count == 2

    d.accept_hunk(0)
    d.reject_hunk(1)
    accepted = d.render_accepted()
    assert isinstance(accepted, str)


def test_pattern_matcher():
    rules = [
        {"tool": "view", "pattern": "**", "action": "allow"},
        {"tool": "str_replace", "pattern": "**", "action": "shadow"},
        {"tool": "rm", "pattern": "**", "action": "deny"},
    ]
    m = PatternMatcher(rules)
    assert m.verify("view", "src/main.py") == "allow"
    assert m.verify("str_replace", "src/main.py") == "shadow"
    assert m.verify("rm", "src/main.py") == "deny"
    assert m.verify("unknown", "src/main.py") == "ask"


def test_pattern_matcher_empty():
    m = PatternMatcher([])
    assert m.verify("anything", "anywhere") == "ask"


def test_native_detection():
    # HAS_NATIVE should be False when Rust extension is not compiled
    # or True when it is. Just verify it's a bool.
    assert isinstance(HAS_NATIVE, bool)
