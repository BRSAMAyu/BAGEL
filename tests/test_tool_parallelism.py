import pytest
from pathlib import Path
from unittest.mock import MagicMock
from bagel.aci.tool_base import Tool, ToolResult
from bagel.aci.tool_augmented_executor import ToolAugmentedExecutor, StepDecision
from bagel.config.loader import ModelRoleConfig

class FakeReadOnlyTool(Tool):
    name = "fake_read"
    description = "Fake read only tool"
    
    @property
    def is_read_only(self) -> bool:
        return True
        
    @property
    def is_concurrency_safe(self) -> bool:
        return True
        
    def run(self, workspace: Path, args: dict) -> ToolResult:
        import time
        # Small delay to simulate execution
        time.sleep(0.05)
        return ToolResult(True, f"Read done for: {args.get('key')}")

def test_parallel_tool_execution(tmp_path):
    gateway = MagicMock()
    config = ModelRoleConfig(provider="openai", model="gpt-4", enabled=True)
    executor = ToolAugmentedExecutor(gateway, config)
    
    tool = FakeReadOnlyTool()
    safe_calls = [
        (tool, StepDecision(thought="t1", tool="fake_read", args={"key": "v1"})),
        (tool, StepDecision(thought="t2", tool="fake_read", args={"key": "v2"})),
    ]
    
    import time
    start = time.monotonic()
    results = executor.run_parallel_tools(safe_calls, tmp_path)
    duration = time.monotonic() - start
    
    assert len(results) == 2
    assert results[0].success
    assert results[0].output == "Read done for: v1"
    assert results[1].success
    assert results[1].output == "Read done for: v2"
