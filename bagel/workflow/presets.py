"""Preset workflow templates for common development tasks.

6 high-quality built-in workflows (not an open-ended engine):
- TDD: write test → run (fail) → implement → run (pass) → commit
- Bugfix: reproduce → locate → fix → verify → commit
- Feature: plan → implement → test → review → commit
- Refactor: analyze → refactor → test → verify → commit
- Migration: analyze → migrate → test → validate data → commit
- Review: analyze changes → annotate risks → suggest fixes
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class StepType(Enum):
    ANALYZE = "analyze"
    TEST = "test"
    IMPLEMENT = "implement"
    VERIFY = "verify"
    REVIEW = "review"
    COMMIT = "commit"


@dataclass
class WorkflowStep:
    name: str
    step_type: StepType
    description: str
    model_tier: str = "medium"  # "fast", "medium", "strong"
    contract: dict[str, Any] = field(default_factory=dict)
    rollback_on_failure: bool = False


@dataclass
class Workflow:
    name: str
    description: str
    steps: list[WorkflowStep]

    def step_names(self) -> list[str]:
        return [s.name for s in self.steps]


# ---------------------------------------------------------------------------
# Preset Workflows
# ---------------------------------------------------------------------------

TDD_WORKFLOW = Workflow(
    name="tdd",
    description="Test-Driven Development: write test first, then implement",
    steps=[
        WorkflowStep("write_test", StepType.IMPLEMENT, "Write failing test for the target behavior", model_tier="medium"),
        WorkflowStep("run_test_fail", StepType.TEST, "Run tests and confirm they fail (red phase)", rollback_on_failure=False),
        WorkflowStep("implement", StepType.IMPLEMENT, "Write minimal code to make tests pass (green phase)", model_tier="medium"),
        WorkflowStep("run_test_pass", StepType.TEST, "Run tests and confirm they pass (green phase)", rollback_on_failure=True),
        WorkflowStep("refactor", StepType.IMPLEMENT, "Refactor if needed while keeping tests green", model_tier="fast"),
        WorkflowStep("final_verify", StepType.VERIFY, "Run full test suite to verify no regressions"),
        WorkflowStep("commit", StepType.COMMIT, "Commit with descriptive message"),
    ],
)

BUGFIX_WORKFLOW = Workflow(
    name="bugfix",
    description="Systematic bug fix: reproduce, locate root cause, fix, verify",
    steps=[
        WorkflowStep("reproduce", StepType.ANALYZE, "Reproduce the bug with a minimal test case", model_tier="medium"),
        WorkflowStep("locate", StepType.ANALYZE, "Locate root cause using traceback, logs, and fault localizer", model_tier="strong"),
        WorkflowStep("fix", StepType.IMPLEMENT, "Apply targeted fix for the root cause", model_tier="strong",
                     contract={"must_fix_root_cause": True}),
        WorkflowStep("verify_fix", StepType.TEST, "Run failing test to confirm fix"),
        WorkflowStep("check_regressions", StepType.VERIFY, "Run full test suite to check for regressions"),
        WorkflowStep("commit", StepType.COMMIT, "Commit bug fix with root cause in message"),
    ],
)

FEATURE_WORKFLOW = Workflow(
    name="feature",
    description="Feature implementation: plan, implement, test, review, commit",
    steps=[
        WorkflowStep("plan", StepType.ANALYZE, "Analyze requirements and identify affected files", model_tier="strong"),
        WorkflowStep("implement", StepType.IMPLEMENT, "Implement the feature", model_tier="medium"),
        WorkflowStep("write_tests", StepType.IMPLEMENT, "Write tests for the new feature", model_tier="fast"),
        WorkflowStep("run_tests", StepType.TEST, "Run tests to verify feature works"),
        WorkflowStep("review", StepType.REVIEW, "Self-review changes for quality and safety"),
        WorkflowStep("commit", StepType.COMMIT, "Commit feature with clear description"),
    ],
)

REFACTOR_WORKFLOW = Workflow(
    name="refactor",
    description="Safe refactoring: analyze, refactor, test, verify",
    steps=[
        WorkflowStep("analyze", StepType.ANALYZE, "Analyze code structure and identify refactoring targets", model_tier="strong"),
        WorkflowStep("refactor", StepType.IMPLEMENT, "Apply refactoring preserving behavior", model_tier="medium",
                     contract={"preserves_behavior": True}),
        WorkflowStep("run_tests", StepType.TEST, "Run tests to verify behavior preserved"),
        WorkflowStep("verify", StepType.VERIFY, "Check for performance or readability regressions"),
        WorkflowStep("commit", StepType.COMMIT, "Commit refactoring with rationale"),
    ],
)

MIGRATION_WORKFLOW = Workflow(
    name="migration",
    description="Schema/data migration: analyze, migrate, test, validate",
    steps=[
        WorkflowStep("analyze", StepType.ANALYZE, "Analyze current schema/data and plan migration", model_tier="strong"),
        WorkflowStep("migrate", StepType.IMPLEMENT, "Apply migration changes", model_tier="strong",
                     contract={"reversible": True}),
        WorkflowStep("test", StepType.TEST, "Run tests to verify migration correctness"),
        WorkflowStep("validate_data", StepType.VERIFY, "Validate data integrity after migration"),
        WorkflowStep("commit", StepType.COMMIT, "Commit migration with rollback instructions"),
    ],
)

REVIEW_WORKFLOW = Workflow(
    name="review",
    description="Code review: analyze changes, annotate risks, suggest fixes",
    steps=[
        WorkflowStep("analyze_changes", StepType.ANALYZE, "Analyze diff for changed files and impact", model_tier="strong"),
        WorkflowStep("identify_risks", StepType.REVIEW, "Identify security, performance, and correctness risks", model_tier="strong"),
        WorkflowStep("suggest_fixes", StepType.REVIEW, "Suggest improvements and fixes"),
    ],
)

WORKFLOWS = {
    "tdd": TDD_WORKFLOW,
    "bugfix": BUGFIX_WORKFLOW,
    "feature": FEATURE_WORKFLOW,
    "refactor": REFACTOR_WORKFLOW,
    "migration": MIGRATION_WORKFLOW,
    "review": REVIEW_WORKFLOW,
}
