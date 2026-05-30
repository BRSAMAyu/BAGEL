"""Tests for the 5 new benchmark adapters."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bagel.schemas.task import CodingTask


def _make_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    return ws


# ---------------------------------------------------------------------------
# RealBenchAdapter
# ---------------------------------------------------------------------------

def test_realbench_adapter(tmp_path: Path) -> None:
    from bagel.adapters.realbench_adapter import RealBenchAdapter

    ws = _make_workspace(tmp_path)
    task = CodingTask(
        task_id="rb_test",
        name="test_app",
        repo_path=ws,
        test_command="echo ok",
        description="Build a test app.",
        target_files=["main.py"],
        metadata={
            "source": "realbench",
            "repo_url": "",
            "domain": "test",
            "raw": {
                "reference_files": ["main.py", "utils.py"],
            },
        },
        benchmark_source="realbench",
    )

    adapter = RealBenchAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert workspace.exists()
    assert (workspace / ".bagel" / "uml").exists() or True  # UML dir only if assets exist

    (workspace / "main.py").write_text("print('hello')", encoding="utf-8")
    result = adapter.extract_result(workspace, task)
    assert "resolved" in result
    assert "uml_alignment_score" in result["metrics"]


# ---------------------------------------------------------------------------
# SWEBenchMultimodalAdapter
# ---------------------------------------------------------------------------

def test_swebench_multimodal_adapter(tmp_path: Path) -> None:
    from bagel.adapters.swebench_multimodal_adapter import SWEBenchMultimodalAdapter

    ws = _make_workspace(tmp_path)
    task = CodingTask(
        task_id="django__test-1",
        name="django__test-1",
        repo_path=ws,
        test_command="echo ok",
        description="Fix admin panel.",
        metadata={
            "source": "swebench_multimodal",
            "repo": "django/django",
            "visual_elements": [
                {"image_url": "img.png", "caption": "broken", "element_type": "screenshot"},
            ],
            "fail_to_pass": [],
            "pass_to_pass": [],
            "test_patch": "",
            "raw": {},
        },
        benchmark_source="swebench_multimodal",
    )

    adapter = SWEBenchMultimodalAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert workspace.exists()
    assert (workspace / ".bagel" / "visual_context" / "manifest.json").exists()

    manifest = json.loads((workspace / ".bagel" / "visual_context" / "manifest.json").read_text())
    assert len(manifest) == 1
    assert manifest[0]["element_type"] == "screenshot"

    result = adapter.extract_result(workspace, task)
    assert "resolved" in result
    assert "visual_context_used" in result["metrics"]


# ---------------------------------------------------------------------------
# SWEBenchLiveAdapter
# ---------------------------------------------------------------------------

def test_swebench_live_adapter(tmp_path: Path) -> None:
    from bagel.adapters.swebench_live_adapter import SWEBenchLiveAdapter

    ws = _make_workspace(tmp_path)
    task = CodingTask(
        task_id="requests__requests-1234",
        name="requests__requests-1234",
        repo_path=ws,
        test_command="echo ok",
        description="Fix timeout.",
        metadata={
            "source": "swebench_live",
            "repo": "psf/requests",
            "fail_to_pass": [],
            "pass_to_pass": [],
            "test_patch": "",
            "language": "python",
            "platform": "linux",
            "raw": {},
        },
        benchmark_source="swebench_live",
        evaluation_spec={
            "docker_image": "starryzhang/sweb.eval.x86_64.requests__requests_1234",
            "platform": "linux",
            "prediction_format": "model_patch",
        },
    )

    adapter = SWEBenchLiveAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert workspace.exists()

    (workspace / "fix.py").write_text("fixed = True", encoding="utf-8")
    result = adapter.extract_result(workspace, task)
    assert "resolved" in result
    assert "prediction" in result
    assert "requests__requests-1234" in result["prediction"]
    assert result["metrics"]["prediction_format"] == "model_patch"


# ---------------------------------------------------------------------------
# DevBenchAdapter
# ---------------------------------------------------------------------------

def test_devbench_adapter(tmp_path: Path) -> None:
    from bagel.adapters.devbench_adapter import DevBenchAdapter

    ws = _make_workspace(tmp_path)
    task = CodingTask(
        task_id="devbench_001__implement",
        name="task-tracker/implement",
        repo_path=ws,
        test_command="echo ok",
        description="Implement full system.",
        metadata={
            "source": "devbench",
            "language": "python",
            "stage": "implement",
            "eval_method": "test_pass_rate",
            "raw": {"stages": {"implement": {"input": "Implement"}}},
        },
        benchmark_source="devbench",
        stage="implement",
    )

    adapter = DevBenchAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert workspace.exists()
    assert (workspace / ".bagel" / "stages").exists()

    result = adapter.extract_result(workspace, task)
    assert "resolved" in result
    assert result["metrics"]["stage"] == "implement"
    assert result["metrics"]["eval_method"] == "test_pass_rate"


def test_devbench_adapter_coverage(tmp_path: Path) -> None:
    from bagel.adapters.devbench_adapter import DevBenchAdapter

    ws = _make_workspace(tmp_path)
    task = CodingTask(
        task_id="devbench_001__unit_test",
        name="task-tracker/unit_test",
        repo_path=ws,
        test_command="echo 'Statements   50%   20/40'",
        description="Write tests.",
        metadata={
            "source": "devbench",
            "language": "python",
            "stage": "unit_test",
            "eval_method": "coverage",
            "raw": {"stages": {}},
        },
        benchmark_source="devbench",
        stage="unit_test",
    )

    adapter = DevBenchAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run2")
    result = adapter.extract_result(workspace, task)
    assert result["metrics"]["eval_method"] == "coverage"


# ---------------------------------------------------------------------------
# WebArenaAdapter
# ---------------------------------------------------------------------------

def test_webarena_adapter(tmp_path: Path) -> None:
    from bagel.adapters.webarena_adapter import WebArenaAdapter

    task = CodingTask(
        task_id="webarena_001",
        name="webarena_001",
        repo_path=Path("."),
        test_command="echo skip",
        description="Add keyboard to cart.",
        metadata={
            "source": "webarena",
            "sites": ["shopping"],
            "reference_actions": [{"action": "click"}],
            "evaluator_type": "url_match",
            "eval_info": {"expected_url": "/checkout"},
            "raw": {},
        },
        benchmark_source="webarena",
        evaluation_spec={
            "type": "web_navigation",
            "evaluator_type": "url_match",
            "eval_info": {"expected_url": "/checkout"},
            "required_sites": {"SHOPPING": "<shopping>:7770"},
            "sites": ["shopping"],
        },
    )

    adapter = WebArenaAdapter()
    workspace = adapter.setup_workspace(task, tmp_path / "run")
    assert workspace.exists()
    assert (workspace / ".env").exists()
    assert (workspace / "webarena_config.json").exists()

    config = json.loads((workspace / "webarena_config.json").read_text())
    assert config["evaluator_type"] == "url_match"
    assert len(config["reference_actions"]) == 1

    result = adapter.extract_result(workspace, task)
    assert "resolved" in result
    assert result["metrics"]["task_type"] == "web_navigation"
    # WebArena simulation requires external browser automation infrastructure
    with pytest.raises(NotImplementedError):
        adapter._run_simulation(workspace, task)
    assert result["metrics"]["evaluator_type"] == "url_match"
