"""Baseline Fairness Contract Tests.

Static contract tests that verify all baselines (vanilla, ReAct, Reflexion,
Best-of-N) use the same environment, model, cost parameters, and that each
baseline handles its core protocol correctly.  These tests do NOT import or
run actual model/environment code -- they only verify code structure.
"""

import ast
import re
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RUN_CONTROL_GROUPS = REPO_ROOT / "experiments" / "swebench" / "scripts" / "run_control_groups.py"
REACT_AGENT = REPO_ROOT / "baselines" / "react_baseline" / "agent.py"
REFLEXION_AGENT = REPO_ROOT / "baselines" / "reflexion_baseline" / "agent.py"
BEST_OF_N_SAMPLER = REPO_ROOT / "baselines" / "best_of_n_baseline" / "sampler.py"


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _read(path: Path) -> str:
    return path.read_text()


def _parse(path: Path) -> ast.Module:
    return ast.parse(_read(path))


# ===========================================================================
# 1. Shared agent config
# ===========================================================================

class TestSharedAgentConfig:
    """All baseline branches must use the same AGENT_CONFIG."""

    def test_all_baselines_use_shared_agent_config(self):
        """Verify that every baseline branch in _run_single_baseline receives
        the same AGENT_CONFIG dict (identical step_limit and cost_limit)."""
        source = _read(RUN_CONTROL_GROUPS)

        # AGENT_CONFIG must define step_limit and cost_limit.
        # Use a greedy match that spans the entire dict (may contain nested braces
        # in f-strings) by matching to the closing brace on its own line.
        config_match = re.search(
            r"AGENT_CONFIG\s*=\s*\{(.*?)\n\}", source, re.DOTALL
        )
        assert config_match, "AGENT_CONFIG dict not found in run_control_groups.py"
        config_body = config_match.group(1)
        assert '"step_limit"' in config_body or "'step_limit'" in config_body, (
            "AGENT_CONFIG missing 'step_limit'"
        )
        assert '"cost_limit"' in config_body or "'cost_limit'" in config_body, (
            "AGENT_CONFIG missing 'cost_limit'"
        )

        # Extract step_limit and cost_limit values
        step_match = re.search(r"['\"]step_limit['\"]\s*:\s*(\d+)", config_body)
        cost_match = re.search(r"['\"]cost_limit['\"]\s*:\s*([\d.]+)", config_body)
        assert step_match, "step_limit value not parseable"
        assert cost_match, "cost_limit value not parseable"

        step_limit = int(step_match.group(1))
        cost_limit = float(cost_match.group(1))

        # _run_single_baseline must pass AGENT_CONFIG to every baseline
        # (no per-branch overrides of step_limit/cost_limit)
        tree = _parse(RUN_CONTROL_GROUPS)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_run_single_baseline":
                body_source = ast.get_source_segment(source, node)
                assert body_source is not None, "Could not extract _run_single_baseline body"

                # Count baseline branches
                vanilla_ok = "agent_config" in body_source and '"vanilla"' in body_source
                react_ok = "agent_config" in body_source and '"react"' in body_source
                reflexion_ok = "agent_config" in body_source and '"reflexion"' in body_source
                best_of_n_ok = ("agent_config" in body_source or "base_config" in body_source) and '"best_of_n"' in body_source

                assert vanilla_ok, "vanilla branch does not use agent_config"
                assert react_ok, "react branch does not use agent_config"
                assert reflexion_ok, "reflexion branch does not use agent_config"
                assert best_of_n_ok, "best_of_n branch does not use agent_config/base_config"

                # Ensure no per-branch step_limit or cost_limit overrides
                for baseline in ["vanilla", "react", "reflexion", "best_of_n"]:
                    branch_block = re.search(
                        rf'baseline_type\s*==\s*["\']' + baseline + r'["\']'
                        r".*?(?=(?:elif|else|def |\Z))",
                        body_source,
                        re.DOTALL,
                    )
                    if branch_block:
                        block = branch_block.group(0)
                        assert "step_limit" not in block or "AGENT_CONFIG" in block, (
                            f"{baseline} branch overrides step_limit separately"
                        )
                        assert "cost_limit" not in block or "AGENT_CONFIG" in block, (
                            f"{baseline} branch overrides cost_limit separately"
                        )
                break
        else:
            pytest.fail("_run_single_baseline function not found")


# ===========================================================================
# 2. Official Docker image
# ===========================================================================

class TestOfficialDockerImage:
    """Baselines must use the official SWE-bench Docker image helper."""

    def test_all_baselines_use_official_docker_image(self):
        source = _read(RUN_CONTROL_GROUPS)

        # Must import get_swebench_docker_image_name
        assert "get_swebench_docker_image_name" in source, (
            "run_control_groups.py does not import get_swebench_docker_image_name"
        )

        # Must call it for image resolution
        assert re.search(
            r"get_swebench_docker_image_name\s*\(", source
        ), "get_swebench_docker_image_name is imported but never called"


# ===========================================================================
# 3. get_model keyword argument
# ===========================================================================

class TestGetModelKeyword:
    """get_model must be called with config= keyword, not positional."""

    def test_all_baselines_use_get_model_config(self):
        source = _read(RUN_CONTROL_GROUPS)

        # Find all get_model calls
        calls = re.findall(r"get_model\s*\([^)]+\)", source)
        assert calls, "No get_model() calls found in run_control_groups.py"

        for call in calls:
            assert "config=" in call, (
                f"get_model called without config= keyword: {call}"
            )


# ===========================================================================
# 4. ReAct parse failure logged
# ===========================================================================

class TestReActParseFailure:
    """ReAct agent must log a warning when no Action block is found."""

    def test_react_parse_failure_recorded(self):
        source = _read(REACT_AGENT)

        # There must be a branch handling the "no action match" case
        # that calls logger.warning (not just pass / silently ignoring)
        assert re.search(
            r"logger\.warning\(.*[Nn]o [Aa]ction", source
        ) or re.search(
            r"logger\.warning\(.*action block", source, re.IGNORECASE
        ), (
            "ReAct agent does not log a warning when no Action block is found"
        )

        # Verify the else branch exists after action_match check
        action_else_pattern = re.compile(
            r"action_match\s*=.*?_ACTION_RE.*?"
            r"if\s+action_match.*?"
            r"else\s*:",
            re.DOTALL,
        )
        assert action_else_pattern.search(source), (
            "ReAct agent missing else branch after action_match check"
        )


# ===========================================================================
# 5. Reflexion cumulative tracking
# ===========================================================================

class TestReflexionCumulative:
    """Reflexion must accumulate cost and reflections across attempts."""

    def test_reflexion_cumulative_tracking(self):
        source = _read(REFLEXION_AGENT)

        # --- Cost accumulation ---
        # self.cost must be accumulated (+=), not reset to 0 between attempts
        # Verify that self.cost += appears somewhere (reflection or similar)
        assert re.search(r"self\.cost\s*\+=", source), (
            "Reflexion agent never accumulates self.cost with +="
        )

        # Verify that self.reflections is appended to (not overwritten)
        assert re.search(r"self\.reflections\.append\(", source), (
            "Reflexion agent never appends to self.reflections"
        )

        # self.reflections must be initialized as a list (with or without type annotation)
        assert re.search(r"self\.reflections\s*:\s*\S+\s*=\s*\[\]", source) or re.search(
            r"self\.reflections\s*=\s*\[\]", source
        ) or re.search(
            r"self\.reflections\s*=\s*list\(", source
        ), "self.reflections not initialized as an empty list"

        # Verify reflections are used in subsequent attempts (injected into prompt)
        assert "self.reflections" in source and re.search(
            r"for\s+\w+\s*,\s*\w+\s+in\s+enumerate\(self\.reflections\)", source
        ) or "reflections" in source.split("self.reflections")[1] if "self.reflections" in source else False, (
            "Reflexion agent accumulates reflections but never injects them into prompts"
        )


# ===========================================================================
# 6. Best-of-N scorer uses test results
# ===========================================================================

class TestBestOfNScorer:
    """Best-of-N _score_patch must run actual tests, not just check patch size."""

    def test_best_of_n_scorer_uses_test_results(self):
        source = _read(BEST_OF_N_SAMPLER)

        # _score_patch method must exist
        assert "_score_patch" in source, "_score_patch method not found in sampler.py"

        # It must run pytest (or equivalent test command)
        score_patch_match = re.search(
            r"def _score_patch\(self\).*?(?=\n    def |\Z)", source, re.DOTALL
        )
        assert score_patch_match, "_score_patch method body not extractable"
        score_body = score_patch_match.group(0)

        assert "pytest" in score_body or "python -m pytest" in score_body, (
            "_score_patch does not run pytest — it must execute actual tests"
        )

        # It must NOT just check if patch is non-empty
        # (that logic should be outside _score_patch)
        assert "len(" not in score_body or "passed" in score_body, (
            "_score_patch appears to only check patch length rather than running tests"
        )


# ===========================================================================
# 7. Prediction output includes exit_status and cost
# ===========================================================================

class TestPredictionOutput:
    """Prediction output must include exit_status and cost fields."""

    def test_prediction_output_includes_exit_status(self):
        source = _read(RUN_CONTROL_GROUPS)

        # Find the pred_line construction.
        # Use greedy match that spans the full dict (may contain f-strings with }).
        pred_match = re.search(r"pred_line\s*=\s*\{(.*?)\n\s*\}", source, re.DOTALL)
        assert pred_match, "pred_line dict not found in run_control_groups.py"
        pred_body = pred_match.group(1)

        assert '"exit_status"' in pred_body or "'exit_status'" in pred_body, (
            "pred_line missing 'exit_status' field"
        )
        assert '"cost"' in pred_body or "'cost'" in pred_body, (
            "pred_line missing 'cost' field"
        )
