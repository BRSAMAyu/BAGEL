from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from bagel.evaluation.metrics import compute_metrics
from bagel.repo.workspace import WorkspaceManager
from bagel.schemas.task import CodingTask, TaskResult


SECRET_PATTERNS = ("sk-", "ghp_", "AKIA", "BEGIN PRIVATE KEY", "api_key", "apikey")


@dataclass(frozen=True)
class ExternalCLIAgent:
    name: str
    command: list[str]
    timeout_seconds: int = 900
    max_budget_usd: float | None = None
    env_allowlist: list[str] = field(default_factory=list)


@dataclass
class ExternalCLIRunReport:
    suite_id: str
    results: list[TaskResult]
    aggregate_metrics: dict[str, Any]
    agent_versions: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_id": self.suite_id,
            "results": [r.model_dump(mode="json") for r in self.results],
            "aggregate_metrics": self.aggregate_metrics,
            "agent_versions": self.agent_versions,
        }


def load_external_cli_agents(path: Path) -> list[ExternalCLIAgent]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [ExternalCLIAgent(**item) for item in data.get("agents", [])]


class ExternalCLIRunner:
    """Runs real external coding CLIs as black-box baselines.

    This runner is intentionally separate from ``BaselineRunner``. Emulator
    baselines answer mechanism questions under controlled prompts; external CLI
    baselines answer product questions and must be reported as black-box runs
    with their exact command, version, stdout/stderr, diff, and test results.
    """

    def __init__(self, runs_dir: Path = Path("runs/external_cli"), disk_limit_mb: int = 20_000) -> None:
        self.runs_dir = runs_dir
        self.disk_limit_mb = disk_limit_mb
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def run_suite(
        self,
        *,
        suite_id: str,
        tasks: list[CodingTask],
        agents: list[ExternalCLIAgent],
        output_path: Path,
        limit: int | None = None,
    ) -> ExternalCLIRunReport:
        selected_tasks = tasks[:limit] if limit else tasks
        checkpoint = output_path.with_suffix(".checkpoint.json")
        results = self._load_checkpoint(checkpoint)
        completed = {(r.task_id, str(r.metrics.get("baseline_kind"))) for r in results}
        versions = {agent.name: self._version_for(agent) for agent in agents}

        for task in selected_tasks:
            for agent in agents:
                key = (task.task_id, agent.name)
                if key in completed:
                    continue
                self._enforce_disk_budget()
                result = self._run_one(task, agent)
                results.append(result)
                completed.add(key)
                self._atomic_write_json(checkpoint, {"results": [r.model_dump(mode="json") for r in results]})

        report = ExternalCLIRunReport(
            suite_id=suite_id,
            results=results,
            aggregate_metrics=compute_metrics(results),
            agent_versions=versions,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write_json(output_path, report.to_dict())
        if checkpoint.exists():
            checkpoint.unlink()
        return report

    def _run_one(self, task: CodingTask, agent: ExternalCLIAgent) -> TaskResult:
        started = time.time()
        wm = WorkspaceManager(self.runs_dir)
        workspace = wm.prepare(task.repo_path, f"external_{agent.name}_{task.task_id}_{int(started)}", base_commit=task.base_commit)
        prompt = _task_prompt(task)
        cmd = [_format_arg(arg, prompt, task, agent) for arg in agent.command]
        log_dir = workspace.run_dir / "external_cli_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        env = self._safe_env(agent)

        try:
            completed = subprocess.run(
                cmd,
                cwd=workspace.root,
                capture_output=True,
                text=True,
                timeout=agent.timeout_seconds,
                env=env,
            )
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            completed = subprocess.CompletedProcess(cmd, returncode=124, stdout=exc.stdout or "", stderr=exc.stderr or "")
            timed_out = True

        stdout = _redact(str(completed.stdout))[-20_000:]
        stderr = _redact(str(completed.stderr))[-20_000:]
        (log_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
        (log_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
        diff = wm.final_diff(workspace.root, base_ref=workspace.initial_commit)
        (workspace.run_dir / "final.patch").write_text(diff, encoding="utf-8")

        test = subprocess.run(
            task.test_command,
            cwd=workspace.root,
            shell=True,
            capture_output=True,
            text=True,
            timeout=min(300, agent.timeout_seconds),
            env=env,
        )
        test_stdout = _redact(test.stdout)[-20_000:]
        test_stderr = _redact(test.stderr)[-20_000:]
        (log_dir / "test_stdout.txt").write_text(test_stdout, encoding="utf-8")
        (log_dir / "test_stderr.txt").write_text(test_stderr, encoding="utf-8")
        success = test.returncode == 0
        elapsed = time.time() - started
        metrics = {
            "baseline_kind": agent.name,
            "external_cli": True,
            "command": [arg if len(arg) < 200 else arg[:200] + "..." for arg in cmd],
            "returncode": completed.returncode,
            "timeout": timed_out,
            "test_returncode": test.returncode,
            "wall_clock_time": elapsed,
            "patch_correctness": success,
            "final_success_rate": 1.0 if success else 0.0,
            "patch_changed_lines": _changed_line_count(diff),
            "stdout_path": str(log_dir / "stdout.txt"),
            "stderr_path": str(log_dir / "stderr.txt"),
        }
        return TaskResult(
            run_id=workspace.run_dir.name,
            task_id=task.task_id,
            success=success,
            final_patch=diff,
            metrics=metrics,
            report_path=str(workspace.run_dir),
        )

    def _safe_env(self, agent: ExternalCLIAgent) -> dict[str, str]:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
        for key in agent.env_allowlist:
            if key in os.environ:
                env[key] = os.environ[key]
        return env

    def _version_for(self, agent: ExternalCLIAgent) -> str:
        executable = shutil.which(agent.command[0]) or agent.command[0]
        for flag in ("--version", "-v"):
            try:
                result = subprocess.run([executable, flag], capture_output=True, text=True, timeout=10)
                text = (result.stdout or result.stderr).strip()
                if result.returncode == 0 and text:
                    return text.splitlines()[0][:200]
            except Exception:
                pass
        return "unknown"

    def _enforce_disk_budget(self) -> None:
        total = 0
        for path in self.runs_dir.rglob("*"):
            if path.is_file():
                try:
                    total += path.stat().st_size
                except OSError:
                    pass
        if total > self.disk_limit_mb * 1024 * 1024:
            raise RuntimeError(f"external CLI runs exceed disk budget: {total / 1024 / 1024:.1f} MB > {self.disk_limit_mb} MB")

    @staticmethod
    def _load_checkpoint(path: Path) -> list[TaskResult]:
        if not path.exists():
            return []
        from pydantic import TypeAdapter

        data = json.loads(path.read_text(encoding="utf-8"))
        return TypeAdapter(list[TaskResult]).validate_python(data.get("results", []))

    @staticmethod
    def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            json.dump(payload, handle, indent=2, default=str)
            tmp = Path(handle.name)
        os.replace(tmp, path)


def _task_prompt(task: CodingTask) -> str:
    return (
        "You are running inside an isolated benchmark workspace. "
        "Fix the coding task by editing files in this repository. "
        "Do not modify unrelated files.\n\n"
        f"Task: {task.description}\n"
        f"Target files: {', '.join(task.target_files)}\n"
        f"Validation command: {task.test_command}\n"
        "When done, leave the repository with the fix applied."
    )


def _format_arg(arg: str, prompt: str, task: CodingTask, agent: ExternalCLIAgent) -> str:
    return (
        arg.replace("{prompt}", prompt)
        .replace("{task_id}", task.task_id)
        .replace("{agent}", agent.name)
    )


def _redact(text: str) -> str:
    redacted = text
    for marker in SECRET_PATTERNS:
        if marker.lower() in redacted.lower():
            redacted = redacted.replace(marker, "[REDACTED]")
    return redacted


def _changed_line_count(diff: str) -> int:
    return sum(1 for line in diff.splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++", "---")))
