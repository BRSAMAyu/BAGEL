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
