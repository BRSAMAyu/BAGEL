from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from bagel.aci.context_manager import ContextManager
from bagel.aci.navigation import SearchDirTool
from bagel.aci.repo_analysis import RepoMapTool
from bagel.aci.tool_augmented_executor import ToolAugmentedExecutor, _extract_localization_terms
from bagel.schemas.task import CodingTask


def _make_task(**kwargs) -> CodingTask:
    defaults = dict(
        task_id="t1",
        name="test_task",
        repo_path=Path("/tmp/fake_repo"),
        test_command="python -m pytest -q test_point.py",
        description="distance calculation wrong",
        target_files=[],
        target_symbol=None,
    )
    defaults.update(kwargs)
    return CodingTask(**defaults)


def test_extract_localization_terms_prefers_useful_identifiers():
    terms = _extract_localization_terms("distance calculation wrong test_issue_11617")
    assert terms[0] == "distance"
    assert "wrong" not in terms
    assert "test_issue_11617" in terms


def test_seed_no_target_context_adds_search_hits(tmp_path):
    repo = tmp_path / "sympy"
    point_dir = repo / "geometry"
    point_dir.mkdir(parents=True, exist_ok=True)
    (point_dir / "point.py").write_text(
        "def distance(self, p):\n    return 1\n",
        encoding="utf-8",
    )
    (point_dir / "tests").mkdir(parents=True, exist_ok=True)
    (point_dir / "tests" / "test_point.py").write_text(
        "def test_issue_11617():\n    assert True\n",
        encoding="utf-8",
    )

    executor = ToolAugmentedExecutor(MagicMock(), MagicMock(enabled=True))
    context = ContextManager()
    task = _make_task(repo_path=repo)

    executor._seed_no_target_context(
        task,
        repo,
        context,
        {"search_dir": SearchDirTool(), "repo_map": RepoMapTool()},
    )

    assert any("No target_files were provided" in finding for finding in context.findings)
    assert any("Search term 'distance' hits" in finding for finding in context.findings)

