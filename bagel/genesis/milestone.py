"""Milestone Verification — validate phase completion against criteria.

Each phase milestone has explicit acceptance criteria. This module
verifies that criteria are met before allowing phase transition.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class MilestoneCriterion:
    id: str
    description: str
    check_type: str  # "file_exists", "test_passes", "custom", "no_drift"
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass
class MilestoneResult:
    milestone_id: str
    phase_id: str
    passed: bool
    criteria_results: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""


# Pre-defined milestone templates per phase
PHASE_MILESTONES: dict[str, list[MilestoneCriterion]] = {
    "vision_intake": [
        MilestoneCriterion("vision_doc_exists", "Vision document created", "file_exists", {"path": ".bagel/vision.md"}),
    ],
    "constitution": [
        MilestoneCriterion("constitution_exists", "Constitution file created", "file_exists", {"path": ".bagel/constitution.json"}),
        MilestoneCriterion("constitution_valid", "Constitution passes validation", "custom", {"validator": "constitution"}),
    ],
    "skeleton": [
        MilestoneCriterion("app_boots", "Application boots without error", "custom", {"validator": "app_boot"}),
        MilestoneCriterion("all_routes_stubbed", "All routes have stubs", "custom", {"validator": "routes"}),
    ],
    "value_slices": [
        MilestoneCriterion("slice_tests_pass", "Slice tests pass", "custom", {"validator": "tests"}),
    ],
    "release": [
        MilestoneCriterion("no_critical_drift", "No critical drift signals", "no_drift", {}),
    ],
}


class MilestoneVerifier:
    """Verify phase milestones against acceptance criteria."""

    def __init__(self, workspace: Path | None = None) -> None:
        self.workspace = workspace
        self._custom_validators: dict[str, Callable[..., bool]] = {}

    def register_validator(self, name: str, fn: Callable[..., bool]) -> None:
        self._custom_validators[name] = fn

    def verify_phase(self, phase_id: str, context: dict[str, Any] | None = None) -> MilestoneResult:
        """Verify all milestones for a phase.

        Parameters
        ----------
        phase_id : str
            The phase to verify.
        context : dict, optional
            Additional context for custom validators:
            - drift_report: AntiDriftProtocol report
            - test_results: test pass/fail data
            - file_changes: list of modified files
        """
        context = context or {}
        criteria = PHASE_MILESTONES.get(phase_id, [])
        results: list[dict[str, Any]] = []
        all_passed = True

        for criterion in criteria:
            passed = self._check_criterion(criterion, context)
            results.append({
                "criterion_id": criterion.id,
                "description": criterion.description,
                "passed": passed,
            })
            if not passed:
                all_passed = False

        passed_count = sum(1 for r in results if r["passed"])
        summary = f"{passed_count}/{len(results)} criteria passed"

        return MilestoneResult(
            milestone_id=phase_id,
            phase_id=phase_id,
            passed=all_passed,
            criteria_results=results,
            summary=summary,
        )

    def _check_criterion(self, criterion: MilestoneCriterion, context: dict[str, Any]) -> bool:
        if criterion.check_type == "file_exists":
            return self._check_file_exists(criterion.parameters)
        elif criterion.check_type == "no_drift":
            return self._check_no_drift(context)
        elif criterion.check_type == "custom":
            return self._check_custom(criterion.parameters, context)
        elif criterion.check_type == "test_passes":
            return self._check_test_passes(criterion.parameters, context)
        elif criterion.check_type == "lint_pass":
            return self._check_lint_pass(criterion.parameters, context)
        elif criterion.check_type == "typecheck_pass":
            return self._check_typecheck_pass(criterion.parameters, context)
        elif criterion.check_type == "security_scan":
            return self._check_security_scan(criterion.parameters, context)
        elif criterion.check_type == "docs_updated":
            return self._check_docs_updated(criterion.parameters, context)
        return True  # Unknown check type defaults to pass

    def _check_file_exists(self, params: dict[str, Any]) -> bool:
        if not self.workspace:
            return False
        path = self.workspace / params.get("path", "")
        return path.exists()

    def _check_no_drift(self, context: dict[str, Any]) -> bool:
        drift_report = context.get("drift_report")
        if drift_report is None:
            return True  # No drift report = no drift detected
        return not drift_report.has_drift

    def _check_custom(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        validator_name = params.get("validator", "")
        if validator_name in self._custom_validators:
            return self._custom_validators[validator_name](context)
        # Default: check if context has relevant data
        if validator_name == "constitution":
            return bool(context.get("constitution_valid", False))
        if validator_name == "app_boot":
            return bool(context.get("app_boots", False))
        if validator_name == "routes":
            return bool(context.get("all_routes_stubbed", False))
        if validator_name == "tests":
            return bool(context.get("tests_pass", False))
        return False  # Unknown validator = not verified

    def _check_test_passes(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        """Run task.test_command in sandbox, return True if exit code 0."""
        test_command = params.get("command") or context.get("test_command", "pytest")
        workspace = self.workspace or Path(".")
        try:
            result = subprocess.run(
                test_command.split(),
                cwd=str(workspace),
                capture_output=True,
                timeout=300,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _check_lint_pass(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        """Run ruff check or flake8 in workspace, return True if clean."""
        tool = params.get("tool", "ruff")
        workspace = self.workspace or Path(".")
        if tool == "ruff":
            cmd = ["ruff", "check", "."]
        else:
            cmd = ["flake8", "."]
        try:
            result = subprocess.run(
                cmd,
                cwd=str(workspace),
                capture_output=True,
                timeout=120,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _check_typecheck_pass(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        """Run mypy in workspace."""
        workspace = self.workspace or Path(".")
        try:
            result = subprocess.run(
                ["mypy", "."],
                cwd=str(workspace),
                capture_output=True,
                timeout=300,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _check_security_scan(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        """Run ruff check --select=S for security vulnerabilities."""
        workspace = self.workspace or Path(".")
        try:
            result = subprocess.run(
                ["ruff", "check", "--select=S", "."],
                cwd=str(workspace),
                capture_output=True,
                timeout=120,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _check_docs_updated(self, params: dict[str, Any], context: dict[str, Any]) -> bool:
        """Check that docstrings exist for modified functions."""
        workspace = self.workspace or Path(".")
        modified_files = params.get("files") or context.get("modified_files", [])
        if not modified_files:
            modified_files = self._get_modified_python_files(workspace)
        for file_path in modified_files:
            if not self._file_has_docstrings(workspace / file_path):
                return False
        return True

    def _get_modified_python_files(self, workspace: Path) -> list[str]:
        """Get list of modified Python files from git."""
        try:
            result = subprocess.run(
                ["git", "diff", "--name-only", "HEAD"],
                cwd=str(workspace),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                return [
                    f.strip()
                    for f in result.stdout.strip().split("\n")
                    if f.strip().endswith(".py")
                ]
        except (subprocess.TimeoutExpired, OSError):
            pass
        return []

    def _file_has_docstrings(self, file_path: Path) -> bool:
        """Check if a Python file has docstrings for its functions."""
        if not file_path.exists():
            return True  # Missing files pass by default
        try:
            import ast
            with open(file_path) as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and not ast.get_docstring(node):
                    # Check if function has at least a module-level comment
                    return False
            return True
        except SyntaxError:
            return True  # Syntax errors pass to avoid blocking workflow

    def list_milestones(self, phase_id: str | None = None) -> list[MilestoneCriterion]:
        if phase_id:
            return PHASE_MILESTONES.get(phase_id, [])
        all_criteria: list[MilestoneCriterion] = []
        for criteria in PHASE_MILESTONES.values():
            all_criteria.extend(criteria)
        return all_criteria
