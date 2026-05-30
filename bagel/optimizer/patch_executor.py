from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from bagel.optimizer.improvement_planner import ImprovementPlan
from bagel.optimizer.regression_guard import RegressionGuard
from bagel.sandbox.command_runner import LocalSandbox
from bagel.sandbox.patch_utils import extract_patch


@dataclass(frozen=True)
class PatchExecutionResult:
    title: str
    attempted: bool
    applied: bool
    accepted: bool
    reason: str
    validation_commands: list[str] = field(default_factory=list)
    validation_outputs: list[dict[str, object]] = field(default_factory=list)
    guard_checks: dict[str, bool] = field(default_factory=dict)
    guard_regressions: list[str] = field(default_factory=list)

    def to_payload(self) -> dict[str, object]:
        return {
            "title": self.title,
            "attempted": self.attempted,
            "applied": self.applied,
            "accepted": self.accepted,
            "reason": self.reason,
            "validation_commands": self.validation_commands,
            "validation_outputs": self.validation_outputs,
            "guard_checks": self.guard_checks,
            "guard_regressions": self.guard_regressions,
        }


class PatchExecutor:
    """Records auto-optimization plans and applies machine-checkable patches.

    Automatic execution is intentionally narrow:
    - the workspace must start clean;
    - the plan must contain an extractable unified diff or str_replace payload;
    - all validation commands must pass.

    Natural-language theory or benchmark changes remain review-only.
    """

    def write_plan(self, plans: list[ImprovementPlan], path: Path) -> None:
        payload = [
            {
                "title": plan.title,
                "suspected_module": plan.suspected_module,
                "allowed_automatic": plan.allowed_automatic,
                "rationale": plan.rationale,
                "proposed_changes": plan.proposed_changes,
                "validation_commands": plan.validation_commands,
                "rollback_condition": plan.rollback_condition,
            }
            for plan in plans
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def execute(
        self,
        plans: list[ImprovementPlan],
        workspace: Path,
        *,
        logs_dir: Path | None = None,
        results_path: Path | None = None,
        sandbox: LocalSandbox | None = None,
        timeout: int = 120,
        guard_commands: list[str] | None = None,
    ) -> list[PatchExecutionResult]:
        """Safely apply automatic plans that contain machine-applicable patches."""
        workspace = workspace.resolve()
        logs_dir = logs_dir.resolve() if logs_dir else workspace / ".bagel" / "optimizer_patch_logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        sandbox = sandbox or LocalSandbox()

        if not self._is_git_workspace(workspace):
            results = [
                PatchExecutionResult(
                    title=plan.title,
                    attempted=False,
                    applied=False,
                    accepted=False,
                    reason="optimizer auto-apply requires a git workspace",
                )
                for plan in plans
            ]
            self._write_results(results, results_path)
            return results

        initial_status = self._git_status(workspace)
        if initial_status:
            results = [
                PatchExecutionResult(
                    title=plan.title,
                    attempted=False,
                    applied=False,
                    accepted=False,
                    reason="workspace is dirty; refusing automatic patch application",
                )
                for plan in plans
            ]
            self._write_results(results, results_path)
            return results

        results: list[PatchExecutionResult] = []
        for plan in plans:
            result = self._execute_one(plan, workspace, logs_dir, sandbox, timeout, guard_commands)
            results.append(result)
        self._write_results(results, results_path)
        return results

    def _execute_one(
        self,
        plan: ImprovementPlan,
        workspace: Path,
        logs_dir: Path,
        sandbox: LocalSandbox,
        timeout: int,
        guard_commands: list[str] | None,
    ) -> PatchExecutionResult:
        if not plan.allowed_automatic:
            return PatchExecutionResult(
                title=plan.title,
                attempted=False,
                applied=False,
                accepted=False,
                reason="plan requires human review",
            )

        raw_patch = "\n\n".join(plan.proposed_changes)
        extracted = extract_patch(raw_patch)
        if not extracted.patch:
            return PatchExecutionResult(
                title=plan.title,
                attempted=False,
                applied=False,
                accepted=False,
                reason="plan has no machine-applicable patch payload",
                validation_commands=plan.validation_commands,
            )

        baseline_diff = self._git_diff(workspace)
        apply_result = sandbox.apply_patch(extracted.patch, workspace, logs_dir=logs_dir)
        if apply_result.exit_code != 0:
            self._restore_diff(workspace, baseline_diff)
            return PatchExecutionResult(
                title=plan.title,
                attempted=True,
                applied=False,
                accepted=False,
                reason=f"patch application failed: {apply_result.stderr[:500]}",
                validation_commands=plan.validation_commands,
            )

        commands = plan.validation_commands or ["git diff --check"]
        validation_outputs: list[dict[str, object]] = []
        for command in commands:
            validation = sandbox.run_command(command, workspace, timeout=timeout, logs_dir=logs_dir)
            validation_outputs.append(
                {
                    "command": command,
                    "exit_code": validation.exit_code,
                    "timed_out": validation.timed_out,
                    "stdout": validation.stdout[-4000:],
                    "stderr": validation.stderr[-4000:],
                }
            )
            if validation.exit_code != 0 or validation.timed_out:
                self._restore_diff(workspace, baseline_diff)
                return PatchExecutionResult(
                    title=plan.title,
                    attempted=True,
                    applied=True,
                    accepted=False,
                    reason=f"validation failed: {command}",
                    validation_commands=commands,
                    validation_outputs=validation_outputs,
                )

        guard = RegressionGuard().run(
            before=[],
            after=[],
            commands=guard_commands or commands,
            cwd=workspace,
        )
        if not guard.accepted:
            self._restore_diff(workspace, baseline_diff)
            return PatchExecutionResult(
                title=plan.title,
                attempted=True,
                applied=True,
                accepted=False,
                reason="regression guard failed",
                validation_commands=commands,
                validation_outputs=validation_outputs,
                guard_checks=guard.checks,
                guard_regressions=guard.regressions,
            )

        return PatchExecutionResult(
            title=plan.title,
            attempted=True,
            applied=True,
            accepted=True,
            reason="patch applied and validation passed",
            validation_commands=commands,
            validation_outputs=validation_outputs,
            guard_checks=guard.checks,
            guard_regressions=guard.regressions,
        )

    @staticmethod
    def _write_results(results: list[PatchExecutionResult], path: Path | None) -> None:
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps([result.to_payload() for result in results], indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _run_git(args: list[str], workspace: Path, *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=workspace,
            input=input_text,
            text=True,
            capture_output=True,
            check=False,
        )

    def _is_git_workspace(self, workspace: Path) -> bool:
        result = self._run_git(["rev-parse", "--is-inside-work-tree"], workspace)
        return result.returncode == 0 and result.stdout.strip() == "true"

    def _git_status(self, workspace: Path) -> str:
        result = self._run_git(["status", "--porcelain"], workspace)
        return result.stdout.strip() if result.returncode == 0 else result.stderr.strip()

    def _git_diff(self, workspace: Path) -> str:
        result = self._run_git(["diff", "--binary", "HEAD"], workspace)
        return result.stdout if result.returncode == 0 else ""

    def _restore_diff(self, workspace: Path, diff: str) -> None:
        self._run_git(["restore", "--worktree", "--staged", "."], workspace)
        self._run_git(["clean", "-fd"], workspace)
        if diff.strip():
            self._run_git(["apply", "--whitespace=nowarn", "-"], workspace, input_text=diff)
