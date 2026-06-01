from __future__ import annotations

import yaml
from typer.testing import CliRunner

from bagel.cli import app
from bagel.workflow import ensure_workflow_scaffold, load_workflow_policy, workflow_context_for_prompt


def test_default_workflow_policy_loads():
    policy = load_workflow_policy()

    assert policy.name == "bagel-default-engineering"
    assert policy.delegation.max_parallel_agents == 3
    assert policy.planning.require_codebase_scan_before_edits is True
    assert "primary_auditor" in policy.multi_model.review_roles
    assert policy.experience.mental_model == "attribution_matrix"
    assert policy.experience.surfaces.vibe == "minimal"
    assert policy.experience.surfaces.agentic == "attribution_dashboard"
    assert policy.experience.debate_mode == "summary"
    assert policy.experience.raw_log_collapse is True
    assert policy.experience.progressive_disclosure is True
    assert policy.experience.fast_path_attribution == "action_attribution"


def test_workflow_context_contains_operational_rules():
    context = workflow_context_for_prompt(load_workflow_policy())

    assert "BAGEL Engineering Workflow Policy" in context
    assert "max_parallel_agents=3" in context
    assert "mental_model=attribution_matrix" in context
    assert "full_attribution_when=" in context
    assert "Genesis upgrade when:" in context
    assert "progressive disclosure" in context
    assert "Make changes reviewable and reversible" in context


def test_project_workflow_override_and_scaffold(tmp_path):
    policy_path = ensure_workflow_scaffold(tmp_path)
    assert policy_path.exists()

    policy_path.write_text(
        """
version: 1
name: custom-workflow
delegation:
  max_parallel_agents: 2
experience:
  vibe_surface: compact
  agentic_surface: checklist_hud
  debate_surface: expanded
  collapse_raw_logs_by_default: false
""",
        encoding="utf-8",
    )

    policy = load_workflow_policy(tmp_path)
    assert policy.name == "custom-workflow"
    assert policy.delegation.max_parallel_agents == 2
    assert policy.experience.surfaces.vibe == "compact"
    assert policy.experience.surfaces.agentic == "checklist_hud"
    assert policy.experience.debate_mode == "expanded"
    assert policy.experience.raw_log_collapse is False
    assert policy.git.enabled is True


def test_cli_workflow_commands(tmp_path):
    runner = CliRunner()

    result = runner.invoke(app, ["workflow", "init", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / ".bagel" / "workflow.yaml").exists()

    result = runner.invoke(app, ["workflow", "show", str(tmp_path)])
    assert result.exit_code == 0
    assert "BAGEL Unified Experience Contract" in result.stdout

    result = runner.invoke(app, ["workflow", "show", str(tmp_path), "--format", "context"])
    assert result.exit_code == 0
    assert "BAGEL Engineering Workflow Policy" in result.stdout

    result = runner.invoke(app, ["workflow", "show", str(tmp_path), "--format", "yaml"])
    assert result.exit_code == 0
    payload = yaml.safe_load(result.stdout)
    assert payload["experience"]["surfaces"]["vibe"] == "minimal"
    assert payload["experience"]["debate_mode"] == "summary"

    (tmp_path / ".bagel" / "workflow.yaml").write_text(result.stdout, encoding="utf-8")
    round_tripped = load_workflow_policy(tmp_path)
    assert round_tripped.experience.surfaces.vibe == "minimal"
    assert round_tripped.experience.debate_mode == "summary"
