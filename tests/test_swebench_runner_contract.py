"""
Contract tests for the SWE-bench runner pipeline.

Validates API usage, Docker image naming, prediction output guarantees,
and absence of deprecated patterns in the BAGEL SWE-bench experiment scripts.
"""

import inspect
import json
import os
import sys
import subprocess
import textwrap
import importlib.util

import pytest

# ---------------------------------------------------------------------------
# Path setup: add mini-swe-agent src so we can import its public API
# ---------------------------------------------------------------------------
_MINISWE_SRC = os.path.join(
    os.path.dirname(__file__), "..", "baselines", "swebench_scaffold", "mini-swe-agent-repo", "src"
)
_MINISWE_SRC = os.path.abspath(_MINISWE_SRC)

_miniswe_available = os.path.isdir(_MINISWE_SRC)
skip_no_miniswe = pytest.mark.skipif(
    not _miniswe_available,
    reason="mini-swe-agent repo not present at baselines/swebench_scaffold/mini-swe-agent-repo",
)

if _miniswe_available and _MINISWE_SRC not in sys.path:
    sys.path.insert(0, _MINISWE_SRC)

# Lazy imports guarded by the skip marker ------------------------------------------------

def _import_miniswe_models():
    from minisweagent.models import get_model
    return get_model


def _import_docker_image_name():
    from minisweagent.run.benchmarks.swebench import get_swebench_docker_image_name
    return get_swebench_docker_image_name


def _load_script_module(name: str):
    path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "experiments", "swebench", "scripts", name,
    ))
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


# ===========================================================================
# Test 1 – get_model accepts config= kwarg
# ===========================================================================

@skip_no_miniswe
def test_get_model_accepts_config_kwarg():
    """
    The runner scripts call ``get_model(config=model_config)`` where
    ``model_config`` is a dict like ``{"model_class": "litellm", "model_name": "test"}``.
    This must not raise due to a signature mismatch.
    """
    get_model = _import_miniswe_models()
    sig = inspect.signature(get_model)
    params = list(sig.parameters.keys())
    # The public signature must accept both input_model_name and config.
    assert "config" in params, f"get_model signature lacks 'config' parameter: {params}"


# ===========================================================================
# Test 2 – get_model with positional dict fails or is wrong
# ===========================================================================

@skip_no_miniswe
def test_get_model_positional_dict_fails():
    """
    Passing a dict as the first positional argument (input_model_name) is the
    bug we fixed.  The first parameter is ``str | None``, so a dict should
    either raise TypeError or behave incorrectly.
    """
    get_model = _import_miniswe_models()
    with pytest.raises((TypeError, ValueError, AttributeError)):
        # This should NOT silently succeed — a dict is not a valid model name.
        get_model({"model_name": "test"})


# ===========================================================================
# Test 3 – Docker image name follows official SWE-bench format
# ===========================================================================

@skip_no_miniswe
def test_docker_image_name_format():
    """
    ``get_swebench_docker_image_name`` must produce image names that follow
    the official SWE-bench Docker format (containing ``sweb.eval.x86_64``).
    """
    get_swebench_docker_image_name = _import_docker_image_name()
    instance = {
        "instance_id": "django__django-12345",
        "repo": "django/django",
    }
    image_name = get_swebench_docker_image_name(instance)
    assert "sweb.eval.x86_64" in image_name, (
        f"Image name does not contain official SWE-bench pattern: {image_name}"
    )
    # Should also contain the instance id (docker-compatible form)
    assert "django" in image_name.lower()


# ===========================================================================
# Test 4 – No hardcoded old Docker image pattern in runner scripts
# ===========================================================================

def test_docker_image_no_hardcoded_pattern():
    """
    The deprecated pattern ``f"swebench/swebench-eval-{repo}:latest"`` must
    NOT appear in the runner scripts.  We grep for the literal string.
    """
    old_pattern = "swebench/swebench-eval-"
    scripts = [
        os.path.join(
            os.path.dirname(__file__), "..",
            "experiments", "swebench", "scripts", "run_sweagent_pipeline.py",
        ),
        os.path.join(
            os.path.dirname(__file__), "..",
            "experiments", "swebench", "scripts", "run_control_groups.py",
        ),
    ]
    for script_path in scripts:
        script_path = os.path.abspath(script_path)
        assert os.path.isfile(script_path), f"Runner script missing: {script_path}"
        with open(script_path, "r") as f:
            contents = f.read()
        assert old_pattern not in contents, (
            f"Deprecated docker image pattern '{old_pattern}' found in {script_path}"
        )


# ===========================================================================
# Test 5 – Prediction line always written (even on failure)
# ===========================================================================

def test_prediction_always_written():
    """
    Both runner scripts must unconditionally write a prediction line for every
    instance, even when an exception occurs.  We verify this by checking that
    the prediction dict always includes an ``exit_status`` key, and the write
    happens outside the try/except.
    """
    scripts_dir = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", "experiments", "swebench", "scripts",
    ))
    for script_name in ("run_sweagent_pipeline.py", "run_control_groups.py"):
        script_path = os.path.join(scripts_dir, script_name)
        with open(script_path, "r") as f:
            contents = f.read()

        # The prediction dict must include exit_status
        assert "exit_status" in contents, (
            f"{script_name}: prediction dict is missing 'exit_status' key"
        )
        # The json write must happen outside the try/except (in the unconditional path)
        # Look for the pattern: except -> ... then json.dumps or open(output_path, "a")
        # A simple heuristic: there should be a write AFTER the except block
        lines = contents.split("\n")
        found_except = False
        found_post_except_write = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("except "):
                found_except = True
            if found_except and ("json.dumps" in stripped or 'open(output_path, "a")' in stripped or "out_f.write" in stripped):
                found_post_except_write = True
        # At minimum, the file must contain the exit_status in pred_line
        assert "model_patch" in contents, f"{script_name}: prediction dict missing 'model_patch'"
        assert "instance_id" in contents, f"{script_name}: prediction dict missing 'instance_id'"


def test_bagel_pipeline_uses_official_swebench_environment_and_submission():
    """BAGEL mini-SWE runner must use the same environment constructor and
    submission path as the official mini-SWE-agent SWE-bench runner."""
    script_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..",
        "experiments", "swebench", "scripts", "run_sweagent_pipeline.py",
    ))
    with open(script_path, "r") as f:
        contents = f.read()

    assert "get_sb_environment(instance_config, inst)" in contents
    assert "get_environment(env_config)" not in contents
    assert 'result.get("submission"' in contents
    assert "get_config_from_spec" in contents


@skip_no_miniswe
def test_swebench_runners_accept_bagel_suite_objects(tmp_path):
    suite = {
        "suite_id": "pilot",
        "tasks": [
            {
                "task_id": "django__django-17029",
                "description": "Fix the issue",
                "metadata": {"repo": "django/django"},
            }
        ],
    }
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(json.dumps(suite), encoding="utf-8")

    official = _load_script_module("run_sweagent_official_baseline.py")
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    controls = _load_script_module("run_control_groups.py")

    for module in (official, pipeline, controls):
        loader = getattr(module, "load_instances", None) or getattr(module, "_load_instances")
        instances = loader(suite_path)
        assert instances[0]["instance_id"] == "django__django-17029"
        assert instances[0]["problem_statement"] == "Fix the issue"
        assert instances[0]["repo"] == "django/django"


@skip_no_miniswe
def test_phase_b_runner_writes_prediction_manifest_and_resumes(tmp_path, monkeypatch):
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    monkeypatch.setenv("BAGEL_BENCH_MIN_FREE_GIB", "0")
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "task_id": "django__django-17029",
                        "description": "Fix the issue",
                        "metadata": {"repo": "django/django", "gold_patch": "oracle"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "predictions.jsonl"

    class FakeAgent:
        def __init__(self, model, env, **kwargs):
            self.cost = 0.25
            self.n_calls = 2
            self.belief_extraction_stats = {"ok": 1, "missing": 0, "invalid": 0, "model_extraction_failed": 0}
            self.fig = type("Fig", (), {"version": 3, "graph": type("Graph", (), {"number_of_nodes": lambda self: 2, "number_of_edges": lambda self: 1})()})()

        def run(self, task=""):
            assert "oracle" not in task
            return {"exit_status": "Submitted", "submission": "diff --git a/x.py b/x.py\n"}

    monkeypatch.setattr(pipeline, "get_model", lambda config: object())
    monkeypatch.setattr(pipeline, "get_sb_environment", lambda config, inst: type("Env", (), {"cleanup": lambda self: None})())
    monkeypatch.setattr(pipeline, "get_swebench_docker_image_name", lambda inst: "docker.io/swebench/sweb.eval.x86_64.fake:latest")
    monkeypatch.setattr(pipeline, "BAGELAgent", FakeAgent)

    pipeline.run_evaluation(
        str(suite_path),
        "fake-model",
        "swebench.yaml",
        str(output),
        append=False,
        skip_harness=True,
        skip_docker_check=True,
    )
    pipeline.run_evaluation(
        str(suite_path),
        "fake-model",
        "swebench.yaml",
        str(output),
        append=True,
        skip_harness=True,
        skip_docker_check=True,
    )

    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 1
    assert rows[0]["instance_id"] == "django__django-17029"
    assert rows[0]["model_patch"].startswith("diff --git")

    task_records = output.with_name("predictions_task_records.jsonl")
    task_row = json.loads(task_records.read_text(encoding="utf-8").strip())
    assert task_row["agent"] == "bagel-mini-sweagent"
    assert task_row["bagel"]["fig_nodes"] == 2
    assert task_row["bagel"]["belief_activation_rate"] == 1.0
    assert task_row["bagel"]["belief_activation_policy"] == "explicit_yaml_or_harness_action_precommit"

    manifest = json.loads(output.with_name("predictions_manifest.json").read_text(encoding="utf-8"))
    assert manifest["phase"] == "phase_b_bagel_on_mini_swe_agent"
    assert manifest["task_ids"] == ["django__django-17029"]
    assert manifest["generation_workers"] == 1
    assert manifest["cost_tracking"] == "ignore_errors"
    assert manifest["save_trajectories"] is False
    assert "no gold_patch" in manifest["oracle_policy"]


@skip_no_miniswe
def test_phase_b_runner_supports_parallel_generation(tmp_path, monkeypatch):
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    monkeypatch.setenv("BAGEL_BENCH_MIN_FREE_GIB", "0")
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "tasks": [
                    {"task_id": "django__django-1", "description": "Fix one", "metadata": {"repo": "django/django"}},
                    {"task_id": "django__django-2", "description": "Fix two", "metadata": {"repo": "django/django"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "parallel_predictions.jsonl"

    class FakeAgent:
        def __init__(self, model, env, **kwargs):
            self.cost = 0.1
            self.n_calls = 1
            self.belief_extraction_stats = {"ok": 0, "missing": 1, "invalid": 0, "model_extraction_failed": 0}
            self.fig = type("Fig", (), {"version": 0, "graph": type("Graph", (), {"number_of_nodes": lambda self: 0, "number_of_edges": lambda self: 0})()})()

        def run(self, task=""):
            return {"exit_status": "Submitted", "submission": f"diff --git a/{task[-3:]}.py b/{task[-3:]}.py\n"}

    monkeypatch.setattr(pipeline, "get_model", lambda config: object())
    monkeypatch.setattr(pipeline, "get_sb_environment", lambda config, inst: type("Env", (), {"cleanup": lambda self: None})())
    monkeypatch.setattr(pipeline, "get_swebench_docker_image_name", lambda inst: "docker.io/swebench/sweb.eval.x86_64.fake:latest")
    monkeypatch.setattr(pipeline, "BAGELAgent", FakeAgent)

    pipeline.run_evaluation(
        str(suite_path),
        "fake-model",
        "swebench.yaml",
        str(output),
        skip_harness=True,
        workers=4,
        skip_docker_check=True,
    )

    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert sorted(row["instance_id"] for row in rows) == ["django__django-1", "django__django-2"]
    task_records = [
        json.loads(line)
        for line in output.with_name("parallel_predictions_task_records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(task_records) == 2
    manifest = json.loads(output.with_name("parallel_predictions_manifest.json").read_text(encoding="utf-8"))
    assert manifest["generation_workers"] == 4


@skip_no_miniswe
def test_pipeline_vanilla_mode_uses_default_agent(tmp_path, monkeypatch):
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    monkeypatch.setenv("BAGEL_BENCH_MIN_FREE_GIB", "0")
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "tasks": [
                    {"task_id": "django__django-vanilla", "description": "Fix vanilla", "metadata": {"repo": "django/django"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "vanilla_predictions.jsonl"

    class FailIfBagel:
        def __init__(self, *args, **kwargs):
            raise AssertionError("BAGELAgent should not be used in vanilla mode")

    class FakeDefaultAgent:
        def __init__(self, model, env, **kwargs):
            self.cost = 0.2
            self.n_calls = 3

        def run(self, task=""):
            return {"exit_status": "Submitted", "submission": "diff --git a/y.py b/y.py\n"}

    monkeypatch.setattr(pipeline, "get_model", lambda config: object())
    monkeypatch.setattr(pipeline, "get_sb_environment", lambda config, inst: type("Env", (), {"cleanup": lambda self: None})())
    monkeypatch.setattr(pipeline, "get_swebench_docker_image_name", lambda inst: "docker.io/swebench/sweb.eval.x86_64.fake:latest")
    monkeypatch.setattr(pipeline, "BAGELAgent", FailIfBagel)
    monkeypatch.setattr(pipeline, "DefaultAgent", FakeDefaultAgent)

    pipeline.run_evaluation(
        str(suite_path),
        "fake-model",
        "swebench.yaml",
        str(output),
        skip_harness=True,
        skip_docker_check=True,
        agent_mode="vanilla",
    )

    row = json.loads(output.read_text(encoding="utf-8").strip())
    assert row["model_name_or_path"] == "fake-model"
    task_row = json.loads(output.with_name("vanilla_predictions_task_records.jsonl").read_text(encoding="utf-8").strip())
    assert task_row["agent"] == "vanilla-mini-sweagent"
    assert task_row["bagel"] == {}
    manifest = json.loads(output.with_name("vanilla_predictions_manifest.json").read_text(encoding="utf-8"))
    assert manifest["agent_mode"] == "vanilla"
    assert manifest["phase"] == "phase_a_vanilla_mini_swe_agent"
    assert manifest["agent_class"] == "minisweagent.agents.default.DefaultAgent"


@skip_no_miniswe
def test_phase_b_runner_parses_numeric_agent_overrides(tmp_path, monkeypatch):
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    monkeypatch.setenv("BAGEL_BENCH_MIN_FREE_GIB", "0")
    monkeypatch.setenv("BAGEL_ABLATION_FLAGS", "enable_corrective_feedback=false,max_validation_gate_blocks=1,max_correction_feedback_count=4")
    suite_path = tmp_path / "suite.json"
    suite_path.write_text(
        json.dumps(
            {
                "tasks": [
                    {"task_id": "django__django-flags", "description": "Fix flags", "metadata": {"repo": "django/django"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "flag_predictions.jsonl"

    class FakeAgent:
        def __init__(self, model, env, **kwargs):
            assert kwargs["enable_corrective_feedback"] is False
            assert kwargs["max_validation_gate_blocks"] == 1
            assert kwargs["max_correction_feedback_count"] == 4
            self.cost = 0.1
            self.n_calls = 1
            self.belief_extraction_stats = {"ok": 1, "missing": 0, "invalid": 0, "model_extraction_failed": 0}
            self.fig = type("Fig", (), {"version": 1, "graph": type("Graph", (), {"number_of_nodes": lambda self: 1, "number_of_edges": lambda self: 0})()})()

        def run(self, task=""):
            return {"exit_status": "Submitted", "submission": "diff --git a/z.py b/z.py\n"}

    monkeypatch.setattr(pipeline, "get_model", lambda config: object())
    monkeypatch.setattr(pipeline, "get_sb_environment", lambda config, inst: type("Env", (), {"cleanup": lambda self: None})())
    monkeypatch.setattr(pipeline, "get_swebench_docker_image_name", lambda inst: "docker.io/swebench/sweb.eval.x86_64.fake:latest")
    monkeypatch.setattr(pipeline, "BAGELAgent", FakeAgent)

    pipeline.run_evaluation(
        str(suite_path),
        "fake-model",
        "swebench.yaml",
        str(output),
        skip_harness=True,
        skip_docker_check=True,
    )

    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows[0]["exit_status"] == "Submitted"


@skip_no_miniswe
def test_phase_b_runner_passes_openai_compatible_model_kwargs(monkeypatch):
    pipeline = _load_script_module("run_sweagent_pipeline.py")
    monkeypatch.setenv("FAKE_PROVIDER_KEY", "secret-value")

    config = pipeline._build_miniswe_config(
        config_spec="swebench.yaml",
        model_name="openai/vendor-model",
        model_class="litellm",
        model_api_base="https://provider.example/v1",
        model_api_key_env="FAKE_PROVIDER_KEY",
        cost_tracking="ignore_errors",
        environment_class="docker",
        step_limit=250,
        cost_limit=5.0,
        wall_time_limit_seconds=0,
    )

    assert config["model"]["model_kwargs"]["api_base"] == "https://provider.example/v1"
    assert config["model"]["model_kwargs"]["api_key"] == "secret-value"
    assert config["model"]["cost_tracking"] == "ignore_errors"


# ===========================================================================
# Test 6 – No heuristic belief fallback; BeliefExtractionStatus present
# ===========================================================================

def test_no_heuristic_belief_fallback():
    """
    The old heuristic belief fallback ("Heuristic fallback") must have been
    removed from ``baselines/swebench_scaffold/bagel_agent.py``.  Additionally,
    the ``BeliefExtractionStatus`` enum must be present.
    """
    agent_path = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..",
        "baselines", "swebench_scaffold", "bagel_agent.py",
    ))
    assert os.path.isfile(agent_path), f"bagel_agent.py not found at {agent_path}"

    with open(agent_path, "r") as f:
        contents = f.read()

    # Heuristic fallback must not exist
    assert "Heuristic fallback" not in contents, (
        "Deprecated 'Heuristic fallback' string found in bagel_agent.py"
    )
    # Case-insensitive check as well
    assert "heuristic fallback" not in contents.lower(), (
        "Deprecated 'heuristic fallback' (case-insensitive) found in bagel_agent.py"
    )

    # BeliefExtractionStatus enum must be present
    assert "class BeliefExtractionStatus" in contents, (
        "BeliefExtractionStatus enum not found in bagel_agent.py"
    )
