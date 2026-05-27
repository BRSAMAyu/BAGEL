from pathlib import Path

from bagel.repo.static_analysis import StaticAnalyzer


def test_extract_necessity_returns_anchored_candidates(tmp_path):
    path = tmp_path / "m.py"
    path.write_text("def f(x):\n    return len(x)\n", encoding="utf-8")
    candidates = StaticAnalyzer().extract_necessity(tmp_path, ["m.py"], None)
    assert candidates
    assert candidates[0]["anchor_type"] == "ast_condition"
    assert candidates[0]["anchor_location"]
