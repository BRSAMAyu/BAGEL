from pathlib import Path

from bagel.runtime_budget import TokenBudgetPartition
from bagel.sandbox.command_runner import LocalSandbox


def test_meta_budget_partition_blocks_after_fraction():
    budget = TokenBudgetPartition(max_tokens=100, meta_budget_fraction=0.3)
    budget.record("primary_auditor", 30)
    assert budget.meta_budget_exhausted
    assert budget.remaining_executor_tokens == 70


def test_sandbox_isolates_cache_environment(tmp_path):
    env = LocalSandbox().isolated_env(tmp_path)
    assert env["PYTHONPYCACHEPREFIX"] == str(tmp_path / ".pycache_isolated")
    assert ".pytest_cache_isolated" in env["PYTEST_ADDOPTS"]
