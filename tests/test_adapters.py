from __future__ import annotations

import subprocess
from pathlib import Path
from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.adapters.terminal_bench_adapter import TerminalBenchAdapter
from bagel.schemas.task import CodingTask


def test_swebench_adapter(tmp_path):
    # Setup mock source repository
    src_repo = tmp_path / "src"
    src_repo.mkdir()
    (src_repo / "hello.py").write_text("print('hello')", encoding="utf-8")
    
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    
    task = CodingTask(
        name="test_swebench",
        repo_path=src_repo,
        test_command="echo 'success'",
        description="desc"
    )
    
    adapter = SWEBenchAdapter()
    workspace = adapter.setup_workspace(task, run_dir)
    
    assert workspace.exists()
    assert (workspace / "hello.py").exists()
    assert (workspace / ".git").exists()
    
    # Introduce diff in workspace
    (workspace / "hello.py").write_text("print('hello world')", encoding="utf-8")
    
    result = adapter.extract_result(workspace, task)
    assert result["resolved"] is True
    assert "hello world" in result["patch"]


def test_terminal_bench_adapter(tmp_path):
    src_repo = tmp_path / "src"
    src_repo.mkdir()
    
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    
    task = CodingTask(
        name="test_terminal",
        repo_path=src_repo,
        test_command="echo 'success'",
        description="desc"
    )
    
    adapter = TerminalBenchAdapter()
    workspace = adapter.setup_workspace(task, run_dir)
    assert workspace.exists()
    
    result = adapter.extract_result(workspace, task)
    assert result["resolved"] is True
