"""Tests for all 5 benchmark data loaders."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bagel.schemas.task import CodingTask


# ---------------------------------------------------------------------------
# RealBench loader
# ---------------------------------------------------------------------------

def test_realbench_loader(tmp_path: Path) -> None:
    data = [
        {
            "task_id": "rb_001",
            "name": "shop-app",
            "domain": "e-commerce",
            "repo_url": "https://github.com/example/shop",
            "requirements": "Build a product catalog with search and filtering.",
            "uml_package_diagram": "<xmi>package</xmi>",
            "uml_class_diagram": "<xmi>class</xmi>",
            "test_spec": {"commands": ["pytest tests/"]},
            "reference_files": ["src/catalog/models.py", "src/catalog/views.py"],
        }
    ]
    jsonl = tmp_path / "realbench.jsonl"
    jsonl.write_text("\n".join(json.dumps(d) for d in data), encoding="utf-8")

    from bagel.benchmarks.loaders.realbench import load_realbench

    tasks = load_realbench(jsonl, {})
    assert len(tasks) == 1

    t = tasks[0]
    assert t.task_id == "rb_001"
    assert t.benchmark_source == "realbench"
    assert "catalog" in t.description
    assert t.multimodal_assets is not None
    assert "uml_package" in t.multimodal_assets
    assert "uml_class" in t.multimodal_assets
    assert t.metadata["domain"] == "e-commerce"
    assert len(t.target_files) == 2


def test_realbench_loader_limit(tmp_path: Path) -> None:
    lines = [json.dumps({"task_id": f"rb_{i}", "name": f"t{i}", "requirements": f"req{i}"}) for i in range(5)]
    jsonl = tmp_path / "realbench.jsonl"
    jsonl.write_text("\n".join(lines), encoding="utf-8")

    from bagel.benchmarks.loaders.realbench import load_realbench

    tasks = load_realbench(jsonl, {}, limit=2)
    assert len(tasks) == 2


# ---------------------------------------------------------------------------
# SWE-bench Multimodal loader
# ---------------------------------------------------------------------------

def test_swebench_multimodal_loader(tmp_path: Path) -> None:
    data = [
        {
            "instance_id": "django__django-12345",
            "repo": "django/django",
            "base_commit": "abc123",
            "problem_statement": "Fix the admin panel layout when sidebar collapses.",
            "FAIL_TO_PASS": ["test_admin_sidebar"],
            "PASS_TO_PASS": ["test_admin_other"],
            "test_patch": "--- a/test.py",
            "visual_elements": [
                {"image_url": "images/screenshot.png", "caption": "broken layout", "element_type": "screenshot"},
            ],
        }
    ]
    jsonl = tmp_path / "swebench_multi.jsonl"
    jsonl.write_text("\n".join(json.dumps(d) for d in data), encoding="utf-8")

    from bagel.benchmarks.loaders.swebench_multi import load_swebench_multimodal

    tasks = load_swebench_multimodal(jsonl, {})
    assert len(tasks) == 1

    t = tasks[0]
    assert t.task_id == "django__django-12345"
    assert t.benchmark_source == "swebench_multimodal"
    assert t.multimodal_assets is not None
    assert "screenshots" in t.multimodal_assets
    assert t.metadata["fail_to_pass"] == ["test_admin_sidebar"]
    assert t.metadata["visual_elements"][0]["element_type"] == "screenshot"


# ---------------------------------------------------------------------------
# SWE-bench-Live loader
# ---------------------------------------------------------------------------

def test_swebench_live_loader(tmp_path: Path) -> None:
    data = [
        {
            "instance_id": "requests__requests-1234",
            "repo": "psf/requests",
            "base_commit": "def456",
            "problem_statement": "Fix timeout handling in async mode.",
            "FAIL_TO_PASS": ["test_timeout"],
            "language": "python",
            "platform": "linux",
            "created_at": "2025-08-15",
        },
        {
            "instance_id": "flask__flask-5678",
            "repo": "pallets/flask",
            "base_commit": "ghi789",
            "problem_statement": "Fix cookie parsing.",
            "FAIL_TO_PASS": ["test_cookie"],
            "language": "python",
            "platform": "linux",
            "created_at": "2025-06-10",
        },
    ]
    jsonl = tmp_path / "swebench_live.jsonl"
    jsonl.write_text("\n".join(json.dumps(d) for d in data), encoding="utf-8")

    from bagel.benchmarks.loaders.swebench_live import load_swebench_live

    # Load all
    tasks = load_swebench_live(jsonl, {})
    assert len(tasks) == 2

    # Filter by month
    tasks_filtered = load_swebench_live(jsonl, {}, start_month="2025-07")
    assert len(tasks_filtered) == 1
    assert tasks_filtered[0].task_id == "requests__requests-1234"

    # Check docker image
    t = tasks[0]
    assert t.benchmark_source == "swebench_live"
    assert t.evaluation_spec is not None
    assert t.evaluation_spec["docker_image"] == "starryzhang/sweb.eval.x86_64.requests_1776_requests-1234"

    # Check prediction format spec
    assert t.evaluation_spec["prediction_format"] == "model_patch"


def test_swebench_live_loader_does_not_leak_gold_patch_targets(tmp_path: Path) -> None:
    row = {
        "instance_id": "requests__requests-1234",
        "repo": "psf/requests",
        "problem_statement": "Fix timeout handling.",
        "patch": "diff --git a/src/leaked.py b/src/leaked.py\n",
    }
    jsonl = tmp_path / "swebench_live.jsonl"
    jsonl.write_text(json.dumps(row), encoding="utf-8")

    from bagel.benchmarks.loaders.swebench_live import load_swebench_live

    tasks = load_swebench_live(jsonl, {})
    assert tasks[0].target_files == []

    oracle_tasks = load_swebench_live(jsonl, {"allow_gold_patch_target_files": True})
    assert oracle_tasks[0].target_files == ["src/leaked.py"]


def test_swebench_live_docker_image_naming() -> None:
    from bagel.benchmarks.loaders.swebench_live import _get_docker_image

    assert _get_docker_image("requests__requests-1234", "linux") == "starryzhang/sweb.eval.x86_64.requests_1776_requests-1234"
    assert _get_docker_image("some__repo-99", "windows") == "starryzhang/sweb.eval.win.some_1776_repo-99"


# ---------------------------------------------------------------------------
# DevBench loader
# ---------------------------------------------------------------------------

def test_devbench_loader(tmp_path: Path) -> None:
    data = {
        "tasks": [
            {
                "task_id": "devbench_py_001",
                "language": "python",
                "repo_name": "task-tracker",
                "prd": "Build a task tracker with priorities.",
                "uml_mermaid": "classDiagram\n    Task --> Priority",
                "stages": {
                    "design": {
                        "input": "Create UML from PRD",
                        "eval_method": "llm_judge",
                    },
                    "implement": {
                        "input": "Implement full system",
                        "test_command": "pytest tests/",
                        "eval_method": "test_pass_rate",
                    },
                    "unit_test": {
                        "input": "Write tests",
                        "eval_method": "coverage",
                    },
                },
            }
        ]
    }
    json_file = tmp_path / "devbench.json"
    json_file.write_text(json.dumps(data), encoding="utf-8")

    from bagel.benchmarks.loaders.devbench import load_devbench

    tasks = load_devbench(json_file, {})
    assert len(tasks) == 3  # 3 stages present

    stages = {t.stage for t in tasks}
    assert stages == {"design", "implement", "unit_test"}

    design_task = next(t for t in tasks if t.stage == "design")
    assert design_task.benchmark_source == "devbench"
    assert "classDiagram" in design_task.description
    assert design_task.multimodal_assets is not None
    assert "uml_mermaid" in design_task.multimodal_assets

    impl_task = next(t for t in tasks if t.stage == "implement")
    assert impl_task.metadata["eval_method"] == "test_pass_rate"


# ---------------------------------------------------------------------------
# WebArena loader
# ---------------------------------------------------------------------------

def test_webarena_loader(tmp_path: Path) -> None:
    data = [
        {
            "task_id": "webarena_001",
            "intent": "Add a wireless keyboard to cart and proceed to checkout.",
            "sites": ["shopping", "reddit"],
            "evaluator_type": "url_match",
            "eval_info": {"expected_url": "/checkout"},
            "action_sequence": [
                {"action": "click", "element": "search_bar"},
                {"action": "type", "text": "wireless keyboard"},
            ],
        }
    ]
    json_file = tmp_path / "webarena.json"
    json_file.write_text(json.dumps(data), encoding="utf-8")

    from bagel.benchmarks.loaders.webarena import load_webarena

    tasks = load_webarena(json_file, {})
    assert len(tasks) == 1

    t = tasks[0]
    assert t.task_id == "webarena_001"
    assert t.benchmark_source == "webarena"
    assert t.evaluation_spec is not None
    assert t.evaluation_spec["type"] == "web_navigation"
    assert t.evaluation_spec["evaluator_type"] == "url_match"
    assert "SHOPPING" in t.evaluation_spec["required_sites"]
    assert len(t.metadata["reference_actions"]) == 2


# ---------------------------------------------------------------------------
# Manifest integration
# ---------------------------------------------------------------------------

def test_load_benchmark_suite_with_new_formats(tmp_path: Path) -> None:
    from bagel.benchmarks.manifest import load_benchmark_suite

    # Create a minimal swebench_live dataset
    data = [{"instance_id": "test__repo-1", "problem_statement": "Fix bug", "repo_path": "."}]
    jsonl = tmp_path / "tasks.jsonl"
    jsonl.write_text(json.dumps(data[0]), encoding="utf-8")

    manifest = {
        "suite_id": "test_live",
        "sources": [
            {"name": "test", "format": "swebench_live_jsonl", "path": str(jsonl)},
        ],
        "agents": [{"name": "bagel_full", "kind": "bagel_full"}],
        "output": "runs/test.json",
    }
    manifest_path = tmp_path / "manifest.yaml"
    import yaml
    manifest_path.write_text(yaml.dump(manifest), encoding="utf-8")

    tasks, agents, output = load_benchmark_suite(manifest_path)
    assert len(tasks) == 1
    assert tasks[0].benchmark_source == "swebench_live"
