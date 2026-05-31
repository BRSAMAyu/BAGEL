from pathlib import Path
import pytest

from bagel.config.loader import BagelConfig
from bagel.runtime import BagelRuntime
from bagel.schemas.task import CodingTask


def test_runtime_repairs_tensor_broadcast_case(tmp_path):
    task = CodingTask(
        task_id="case",
        name="case",
        repo_path=Path("examples/tensor_broadcasting_mismatch/buggy_tensor"),
        test_command="python -m pytest -q",
        description="Fix singleton broadcasting mismatch.",
        target_files=["bagel_target.py"],
        target_symbol="bagel_target:add_broadcast",
    )
    config = BagelConfig()
    config.runtime.runs_dir = tmp_path / "runs"
    result = BagelRuntime(config).run_task(task)
    assert result.success
    assert result.metrics["recovery_after_first_failure"] is True
    assert result.metrics["regression_breakage_rate"] == 0.0
    assert result.metrics["interventional_feedback_shift"] >= 0.0
    assert "cannot broadcast lengths" in result.final_patch
    assert result.events_path and Path(result.events_path).exists()


def test_runtime_async_generator(tmp_path):
    task = CodingTask(
        task_id="case-async",
        name="case-async",
        repo_path=Path("examples/tensor_broadcasting_mismatch/buggy_tensor"),
        test_command="python -m pytest -q",
        description="Fix singleton broadcasting mismatch.",
        target_files=["bagel_target.py"],
        target_symbol="bagel_target:add_broadcast",
    )
    config = BagelConfig()
    config.runtime.runs_dir = tmp_path / "runs_async"
    runtime = BagelRuntime(config)
    
    import asyncio
    events = []
    
    async def collect():
        async for event in runtime.run_task_async(task):
            events.append(event)
            
    asyncio.run(collect())
        
    assert len(events) > 0
    # The last event should be RunFinished or RunFailed
    from bagel.runtime.events import RunFinished, RunFailed
    assert isinstance(events[-1], (RunFinished, RunFailed))


def test_runtime_session_resumption(tmp_path):
    task = CodingTask(
        task_id="case-resume",
        name="case-resume",
        repo_path=Path("examples/tensor_broadcasting_mismatch/buggy_tensor"),
        test_command="python -m pytest -q",
        description="Fix singleton broadcasting mismatch.",
        target_files=["bagel_target.py"],
        target_symbol="bagel_target:add_broadcast",
    )
    config = BagelConfig()
    config.runtime.runs_dir = tmp_path / "runs_resume"
    runtime = BagelRuntime(config)
    result = runtime.run_task(task)
    assert result.success

    # Manually append a simulated ModelCallRecorded event to the SQLite database
    from bagel.event_store.sqlite_store import SQLiteEventStore
    store = SQLiteEventStore(Path(result.events_path))
    store.append_event(
        run_id=result.run_id,
        task_id=task.task_id,
        graph_version=1,
        event_type="ModelCallRecorded",
        payload={
            "role": "executor",
            "model_id": "MiniMax-M2.7",
            "token_in": 100,
            "token_out": 50,
            "cost_usd": 0.01,
            "latency_ms": 1500,
            "cache_creation_input_tokens": 10,
            "cache_read_input_tokens": 20,
        }
    )
    store.close()
    
    # Now resume the session in a fresh runtime instance
    fresh_runtime = BagelRuntime(config)
    fig = fresh_runtime.resume_session(result.run_id, task.repo_path)
    
    # Assert that beliefs were correctly replayed into the fresh FIGStore
    assert len(fig.active_beliefs()) > 0
    # Assert that pricing ledger metrics were replayed
    assert fresh_runtime._model_cost_total > 0 or fresh_runtime._model_token_total > 0


