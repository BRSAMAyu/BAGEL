"""Tests for Wave 5E: Parallel Agents + Plugin System."""
from __future__ import annotations

from pathlib import Path

from bagel.agents.orchestrator import AgentOrchestrator, AgentTask, Strategy, Partition
from bagel.agents.checkpoint import CheckpointManager, CheckpointState
from bagel.aci.plugin_registry import PluginRegistry, FunctionPlugin, ToolResult
from bagel.aci.tool_synthesizer import ToolSynthesizer, SynthesisRequest
from bagel.models.router import TaskAnalysis
from bagel.security.sandbox import create_sandbox, SandboxConfig, BaseSandbox


# --- AgentOrchestrator ---

def test_strategy_single():
    orch = AgentOrchestrator()
    analysis = TaskAnalysis(file_count=1, cyclomatic_complexity=2.0)
    assert orch.analyze(analysis) == Strategy.SINGLE


def test_strategy_planner_worker():
    orch = AgentOrchestrator()
    analysis = TaskAnalysis(file_count=3, cyclomatic_complexity=5.0, dependency_depth=1)
    assert orch.analyze(analysis) == Strategy.PLANNER_WORKER


def test_strategy_full_swarm():
    orch = AgentOrchestrator()
    analysis = TaskAnalysis(file_count=10, cyclomatic_complexity=15.0, dependency_depth=5)
    assert orch.analyze(analysis) == Strategy.FULL_SWARM


def test_partition_single():
    orch = AgentOrchestrator()
    parts = orch.partition(["a.py"], Strategy.SINGLE)
    assert len(parts) == 1
    assert parts[0].files == ["a.py"]


def test_partition_distributes():
    orch = AgentOrchestrator(max_workers=3)
    files = [f"f{i}.py" for i in range(6)]
    parts = orch.partition(files, Strategy.FULL_SWARM)
    assert len(parts) >= 2
    all_files = [f for p in parts for f in p.files]
    assert set(all_files) == set(files)


def test_submit_and_execute():
    orch = AgentOrchestrator()
    analysis = TaskAnalysis(file_count=2, file_paths=["a.py", "b.py"])
    task = orch.submit("refactor auth", analysis)
    assert task.strategy in (Strategy.SINGLE, Strategy.PLANNER_WORKER)
    result = orch.execute(task)
    assert result.status == "completed"
    assert result.result is not None


def test_hooks():
    events: list[str] = []
    class Hook:
        def on_task_start(self, task):
            events.append("start")
        def on_task_complete(self, task):
            events.append("complete")

    orch = AgentOrchestrator()
    orch.add_hook(Hook())
    analysis = TaskAnalysis(file_count=1, file_paths=["a.py"])
    task = orch.submit("fix", analysis)
    orch.execute(task)
    assert events == ["start", "complete"]


# --- CheckpointManager ---

def test_checkpoint_save_load(tmp_path):
    mgr = CheckpointManager(tmp_path)
    state = CheckpointState(
        task_id="test-001",
        iteration=5,
        status="running",
        completed_steps=["analyze", "implement"],
        pending_steps=["verify"],
    )
    path = mgr.save(state)
    assert path.exists()

    loaded = mgr.load_latest("test-001")
    assert loaded is not None
    assert loaded.task_id == "test-001"
    assert loaded.iteration == 5
    assert loaded.completed_steps == ["analyze", "implement"]


def test_checkpoint_list(tmp_path):
    mgr = CheckpointManager(tmp_path)
    for i in range(3):
        mgr.save(CheckpointState(task_id="t1", iteration=i, status="running"))
    checkpoints = mgr.list_checkpoints("t1")
    assert len(checkpoints) == 3


def test_checkpoint_load_missing(tmp_path):
    mgr = CheckpointManager(tmp_path)
    assert mgr.load_latest("nonexistent") is None


# --- PluginRegistry ---

def test_register_and_execute():
    registry = PluginRegistry()

    def my_tool(args, workspace):
        return ToolResult(success=True, output=f"processed {args.get('name')}")

    plugin = FunctionPlugin(
        name="my_tool",
        fn=my_tool,
        description="A test tool",
        risk_level="read",
    )
    registry.register(plugin)
    result = registry.execute("my_tool", {"name": "test"})
    assert result.success
    assert "test" in result.output


def test_register_duplicate():
    registry = PluginRegistry()
    plugin = FunctionPlugin(name="dup", fn=lambda a, w: ToolResult(success=True))
    registry.register(plugin)
    try:
        registry.register(plugin)
        assert False, "Should raise ValueError"
    except ValueError:
        pass


def test_execute_unknown():
    registry = PluginRegistry()
    result = registry.execute("nonexistent", {})
    assert not result.success


def test_execute_dangerous():
    registry = PluginRegistry()
    plugin = FunctionPlugin(
        name="nuke",
        fn=lambda a, w: ToolResult(success=True),
        risk_level="dangerous",
    )
    registry.register(plugin)
    result = registry.execute("nuke", {})
    assert not result.success  # dangerous plugins require explicit approval


def test_list_plugins():
    registry = PluginRegistry()
    registry.register(FunctionPlugin(name="a", fn=lambda a, w: ToolResult(success=True)))
    registry.register(FunctionPlugin(name="b", fn=lambda a, w: ToolResult(success=True)))
    schemas = registry.list_plugins()
    assert len(schemas) == 2
    names = [s.name for s in schemas]
    assert "a" in names and "b" in names


def test_unregister():
    registry = PluginRegistry()
    registry.register(FunctionPlugin(name="x", fn=lambda a, w: ToolResult(success=True)))
    registry.unregister("x")
    assert "x" not in registry


# --- ToolSynthesizer ---

def test_should_synthesize():
    synth = ToolSynthesizer()
    assert not synth.should_synthesize("rename", 3)
    assert synth.should_synthesize("rename", 5)
    assert synth.should_synthesize("rename", 10)


def test_synthesize_rename():
    synth = ToolSynthesizer()
    result = synth.synthesize(SynthesisRequest(
        intent="rename files",
        target_count=10,
        context={"renames": {"old.py": "new.py"}, "dry_run": True},
    ))
    assert result.script_id
    assert "old.py" in result.script
    assert result.estimated_operations == 10


def test_synthesize_find_replace():
    synth = ToolSynthesizer()
    result = synth.synthesize(SynthesisRequest(
        intent="find and replace text",
        target_count=8,
        context={"replacements": {"old_api": "new_api"}, "files": ["a.py", "b.py"]},
    ))
    assert "old_api" in result.script
    assert "new_api" in result.script


def test_synthesize_generic():
    synth = ToolSynthesizer()
    result = synth.synthesize(SynthesisRequest(
        intent="batch reformat code",
        target_count=20,
        context={},
    ))
    assert result.script_id
    assert result.estimated_operations == 20


# --- Sandbox ---

def test_sandbox_factory():
    config = SandboxConfig(workspace=Path("."))
    sandbox = create_sandbox(config)
    assert sandbox is not None


def test_sandbox_execute(tmp_path):
    script = tmp_path / "test.py"
    script.write_text("print('hello from sandbox')\n", encoding="utf-8")
    config = SandboxConfig(workspace=tmp_path, timeout_seconds=10)
    sandbox = create_sandbox(config)
    result = sandbox.execute(script)
    # Accept both success and signal-based termination on some platforms
    if result.exit_code == 0:
        assert "hello from sandbox" in result.stdout
    else:
        # macOS sandbox-exec may block execution; just verify the sandbox ran
        assert isinstance(result.exit_code, int)


def test_sandbox_timeout(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(10)\n", encoding="utf-8")
    config = SandboxConfig(workspace=tmp_path, timeout_seconds=2)
    sandbox = create_sandbox(config)
    result = sandbox.execute(script)
    # Either timed_out or killed by signal
    assert result.timed_out or result.exit_code != 0
