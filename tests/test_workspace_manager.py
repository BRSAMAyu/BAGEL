from __future__ import annotations

import subprocess
from pathlib import Path

from bagel.repo.workspace import WorkspaceManager


def test_final_diff_falls_back_on_invalid_base_ref(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "file.py").write_text("value = 1\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "bagel@example.local"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "BAGEL Runtime"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "file.py"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    workspace = WorkspaceManager(tmp_path / "runs").prepare(repo, "run_1")
    (workspace.root / "file.py").write_text("value = 2\n", encoding="utf-8")

    diff = WorkspaceManager(tmp_path / "runs").final_diff(workspace.root, base_ref="does-not-exist")

    assert "value = 2" in diff


def test_workspace_gitignore_excludes_sandbox_artifacts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "file.py").write_text("value = 1\n", encoding="utf-8")

    workspace = WorkspaceManager(tmp_path / "runs").prepare(repo, "run_1")
    gitignore = (workspace.root / ".gitignore").read_text(encoding="utf-8")

    assert ".sandbox_containment/" in gitignore
    assert ".pip_cache_isolated/" in gitignore
