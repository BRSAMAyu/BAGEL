from pathlib import Path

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
