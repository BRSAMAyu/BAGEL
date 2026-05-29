from __future__ import annotations
from pathlib import Path
from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.adapters.terminal_bench_adapter import TerminalBenchAdapter
from bagel.schemas.task import CodingTask


def test_swebench_adapter_real(tmp_path):
    adapter = SWEBenchAdapter()
    
    # 1. Setup workspace
    dummy_repo = tmp_path / "dummy_repo"
    dummy_repo.mkdir()
    (dummy_repo / "bagel_target.py").write_text("def test(): pass", encoding="utf-8")
    
    task = CodingTask(
        name="SWE-bench Real Verification",
        repo_path=dummy_repo,
        test_command="pytest",
        description="Verify SWEBench Adapter",
        metadata={
            "fail_to_pass": ["tests/test_dummy.py::test_fail"],
            "pass_to_pass": ["tests/test_dummy.py::test_pass"]
        }
    )
    
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert (workspace / "bagel_target.py").exists()
    
    # Extract outcomes (will fail because pytest has no test files yet, but runs correctly)
    res = adapter.extract_result(workspace, task)
    assert "resolved" in res
    assert "fail_to_pass_resolved" in res["metrics"]


def test_terminal_bench_adapter_real(tmp_path):
    adapter = TerminalBenchAdapter()
    
    dummy_repo = tmp_path / "dummy_repo"
    dummy_repo.mkdir()
    
    task = CodingTask(
        name="Terminal-bench Real Verification",
        repo_path=dummy_repo,
        test_command="echo hello",
        description="Verify Terminal-Bench Adapter",
    )
    
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    res = adapter.extract_result(workspace, task)
    assert res["resolved"] is True
    assert res["metrics"]["terminal_verified"] is True
