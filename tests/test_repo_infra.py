from __future__ import annotations

from pathlib import Path

from bagel.config.profiles import AgentProfile, capabilities_for
from bagel.probe.sanity import TypeProfiler
from bagel.repo.edit_engine import StructuredEditEngine
from bagel.repo.repo_map import RepoMapper
from bagel.repo.search import RepoSearch
from bagel.repo.test_discovery import TestDiscovery
from bagel.repo.workspace import WorkspaceManager


def test_repo_map_search_edit_and_test_discovery(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    (root / "bagel_target.py").write_text("def target(x):\n    return x + 1\n", encoding="utf-8")
    (root / "tests" / "test_bagel_target.py").write_text("from bagel_target import target\n", encoding="utf-8")

    repo_map = RepoMapper().build(root)
    assert repo_map.files
    assert RepoMapper().rank_relevant_files(repo_map, "target")[0].path == "bagel_target.py"
    assert RepoSearch().symbol_search(root, "target")[0].file == "bagel_target.py"
    assert "return x + 1" in RepoSearch().open_file(root, "bagel_target.py")

    edit = StructuredEditEngine().replace_text(root, "bagel_target.py", "return x + 1", "return x + 2")
    assert edit.changed
    assert "return x + 2" in (root / "bagel_target.py").read_text(encoding="utf-8")

    plan = TestDiscovery().discover(root, target_files=["bagel_target.py"])
    assert plan.full_command == "python -m pytest -q"
    assert plan.targeted_commands


def test_workspace_checkpoint_restore(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.py").write_text("x = 1\n", encoding="utf-8")
    manager = WorkspaceManager(tmp_path / "runs")
    workspace = manager.prepare(source, "run_checkpoint")
    checkpoint = manager.create_workspace_checkpoint(workspace.root, "before change")
    (workspace.root / "a.py").write_text("x = 2\n", encoding="utf-8")
    manager.restore_checkpoint(workspace.root, checkpoint)
    assert (workspace.root / "a.py").read_text(encoding="utf-8") == "x = 1\n"


def test_profiles_keep_core_and_infra_separate() -> None:
    core = capabilities_for(AgentProfile.BAGEL_CORE)
    infra = capabilities_for(AgentProfile.BAGEL_CODER_INFRA)
    assert "evidence_matrix" in core
    assert "repo_map" not in core
    assert "repo_map" in infra
    assert "long_term_memory" not in infra


def test_type_profiler_infers_numeric_sequence_from_ast(tmp_path: Path) -> None:
    (tmp_path / "bagel_target.py").write_text(
        "\n".join(
            [
                "def target(values):",
                "    total = sum(values)",
                "    return [int(v / total * 100) for v in values]",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    runtime_type = TypeProfiler().inspect("bagel_target:target", tmp_path)

    assert runtime_type.is_numeric()
    assert runtime_type.is_tensor_like()
    assert {"numeric", "sequence"} <= runtime_type.labels
