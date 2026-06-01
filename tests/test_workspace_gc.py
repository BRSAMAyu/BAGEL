from __future__ import annotations

import os
import time
from pathlib import Path
import pytest
import shutil

from bagel.repo.workspace import WorkspaceManager


def test_garbage_collect_cleans_finished_runs(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    
    # 1. Create a simulated finished run
    run_finished = runs_dir / "run_finished"
    run_finished.mkdir()
    workspace = run_finished / "workspace"
    workspace.mkdir()
    shadow = run_finished / "shadow_worktrees"
    shadow.mkdir()
    
    # Write some files in workspace
    (workspace / "file.py").write_text("print('test')", encoding="utf-8")
    
    # Write finished indicator
    metrics_file = run_finished / "metrics.json"
    metrics_file.write_text("{}", encoding="utf-8")
    
    wm = WorkspaceManager(runs_dir)
    wm.garbage_collect()
    
    # Assert workspace and shadow worktrees are deleted
    assert not workspace.exists()
    assert not shadow.exists()
    
    # Assert finished indicator and the run directory still exist (useful reports are kept!)
    assert run_finished.exists()
    assert metrics_file.exists()


def test_garbage_collect_cleans_old_abandoned_runs(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    
    # 2. Create a simulated old abandoned run
    run_old = runs_dir / "run_old"
    run_old.mkdir()
    workspace = run_old / "workspace"
    workspace.mkdir()
    shadow = run_old / "shadow_worktrees"
    shadow.mkdir()
    
    # Set back the modification time of run_old to 2 hours ago (7200s)
    now = time.time()
    old_time = now - 7200
    os.utime(run_old, (old_time, old_time))
    
    wm = WorkspaceManager(runs_dir)
    wm.garbage_collect(max_age_seconds=3600)
    
    # Assert workspace and shadow worktrees are deleted because it's old
    assert not workspace.exists()
    assert not shadow.exists()
    assert run_old.exists()


def test_garbage_collect_does_not_clean_active_runs(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    
    # 3. Create a simulated active run (no finished indicator, modified recently)
    run_active = runs_dir / "run_active"
    run_active.mkdir()
    workspace = run_active / "workspace"
    workspace.mkdir()
    shadow = run_active / "shadow_worktrees"
    shadow.mkdir()
    
    # Modified just now
    wm = WorkspaceManager(runs_dir)
    wm.garbage_collect(max_age_seconds=3600)
    
    # Assert workspace and shadow worktrees STILL EXIST because they are active
    assert workspace.exists()
    assert shadow.exists()
    assert run_active.exists()


def test_prepare_triggers_garbage_collect(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    
    # Create a dummy repo
    repo = tmp_path / "dummy_repo"
    repo.mkdir()
    (repo / "file.py").write_text("print('hello')", encoding="utf-8")
    
    # Create an old abandoned run in the runs directory
    run_old = runs_dir / "run_old"
    run_old.mkdir()
    old_workspace = run_old / "workspace"
    old_workspace.mkdir()
    
    old_time = time.time() - 7200
    os.utime(run_old, (old_time, old_time))
    
    # Prepare a new workspace using WorkspaceManager
    wm = WorkspaceManager(runs_dir)
    # Mock garbage_collect to use 3600 max age so that the old run is cleaned
    # We call prepare, which internally calls garbage_collect()
    # Note: garbage_collect() inside prepare uses default max_age_seconds=3600, which is perfect for our 2h old run
    wm.prepare(repo, "run_new")
    
    # Assert that run_old workspace is cleaned up automatically
    assert not old_workspace.exists()
    
    # Assert new run workspace exists
    assert (runs_dir / "run_new" / "workspace").exists()
