from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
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
    env: dict[str, str] = field(default_factory=dict)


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

    def run_swebench_suite(
        self,
        *,
        suite_id: str,
        tasks: list[CodingTask],
        agent: ExternalCLIAgent,
        predictions_path: Path,
        dataset_name: str = "princeton-nlp/SWE-bench_Verified",
        limit: int | None = None,
        append: bool = False,
        redo_existing: bool = False,
        skip_harness: bool = True,
        harness_workers: int = 4,
    ) -> dict[str, Any]:
        """Run one black-box CLI on SWE-bench tasks and emit standard predictions.

        This path is intentionally stricter than ``run_suite``: the prompt does
        not include target files, tests, gold patches, or raw patches, and the
        prediction JSONL contains only fields accepted by the official harness.
        All product-level metadata is written to sidecar files.
        """
        selected_tasks = tasks[:limit] if limit else tasks
        predictions_path.parent.mkdir(parents=True, exist_ok=True)
        task_records_path = predictions_path.with_name(predictions_path.stem + "_task_records.jsonl")
        failures_path = predictions_path.with_name(predictions_path.stem + "_failures.jsonl")
        manifest_path = predictions_path.with_name(predictions_path.stem + "_manifest.json")

        if not append:
            for path in (predictions_path, task_records_path, failures_path):
                path.write_text("", encoding="utf-8")

        completed = _load_prediction_instance_ids(predictions_path) if append and not redo_existing else set()
        results: list[dict[str, Any]] = []
        version = self._version_for(agent)

        for index, task in enumerate(selected_tasks):
            if task.task_id in completed:
                continue
            self._enforce_disk_budget()
            prediction, task_record, failure_record = self._run_one_swebench_prediction(
                task=task,
                agent=agent,
                task_index=index,
                total_tasks=len(selected_tasks),
            )
            self._append_jsonl(predictions_path, prediction)
            self._append_jsonl(task_records_path, task_record)
            if failure_record:
                self._append_jsonl(failures_path, failure_record)
            results.append(task_record)

        manifest = {
            "phase": "phase_c_bagel_cli_blackbox",
            "suite_id": suite_id,
            "dataset_name": dataset_name,
            "predictions_path": str(predictions_path),
            "task_records_path": str(task_records_path),
            "failures_path": str(failures_path),
            "agent": agent.name,
            "agent_version": version,
            "task_count": len(selected_tasks),
            "prediction_count": _count_jsonl_rows(predictions_path),
            "completed_task_ids": sorted(_load_prediction_instance_ids(predictions_path)),
            "created_at_unix": int(time.time()),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "oracle_policy": (
                "problem_statement_only; no target_files, gold_patch, raw patch, "
                "test_patch, fail_to_pass, or pass_to_pass are passed to the CLI prompt"
            ),
            "harness": {"skipped": skip_harness, "workers": harness_workers},
        }

        if not skip_harness:
            harness_cmd = [
                sys.executable,
                "-m",
                "swebench.harness.run_evaluation",
                "--dataset_name",
                dataset_name,
                "--predictions_path",
                str(predictions_path),
                "--log_level",
                "1",
                "--max_workers",
                str(harness_workers),
            ]
            started = time.time()
            harness = subprocess.run(harness_cmd, capture_output=True, text=True)
            manifest["harness"] = {
                "skipped": False,
                "workers": harness_workers,
                "command": harness_cmd,
                "returncode": harness.returncode,
                "wall_clock_time": time.time() - started,
                "stdout_tail": _redact(harness.stdout)[-20_000:],
                "stderr_tail": _redact(harness.stderr)[-20_000:],
            }
            if harness.returncode != 0:
                self._atomic_write_json(manifest_path, manifest)
                raise RuntimeError(f"SWE-bench harness failed with exit code {harness.returncode}")

        self._atomic_write_json(manifest_path, manifest)
        return manifest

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

    def _run_one_swebench_prediction(
        self,
        *,
        task: CodingTask,
        agent: ExternalCLIAgent,
        task_index: int,
        total_tasks: int,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
        started = time.time()
        wm = WorkspaceManager(self.runs_dir)
        run_id = f"swebench_{_safe_token(agent.name)}_{_safe_token(task.task_id)}_{int(started)}"

        workspace = None
        diff = ""
        stdout = ""
        stderr = ""
        error_msg = ""
        timed_out = False
        returncode: int | None = None
        base_commit_verified = False
        prompt = _swebench_prompt(task)
        command_record: list[str] = []

        try:
            workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
            base_commit_verified = _base_commit_verified(workspace.root, task.base_commit, workspace.initial_commit)
            if task.base_commit and not base_commit_verified:
                raise RuntimeError(f"base_commit checkout failed or mismatched: {task.base_commit}")

            log_dir = workspace.run_dir / "external_cli_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            prompt_path = log_dir / "prompt.txt"
            eval_trace_path = log_dir / "bagel_eval_trace.json"
            prompt_path.write_text(prompt, encoding="utf-8")

            cmd = [
                _format_arg(
                    arg,
                    prompt,
                    task,
                    agent,
                    workspace=workspace.root,
                    run_dir=workspace.run_dir,
                    prompt_path=prompt_path,
                    eval_trace_path=eval_trace_path,
                )
                for arg in agent.command
            ]
            command_record = [arg if len(arg) < 200 else arg[:200] + "..." for arg in cmd]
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
                returncode = completed.returncode
            except subprocess.TimeoutExpired as exc:
                completed = subprocess.CompletedProcess(cmd, returncode=124, stdout=exc.stdout or "", stderr=exc.stderr or "")
                timed_out = True
                returncode = 124

            stdout = _redact(str(completed.stdout))[-20_000:]
            stderr = _redact(str(completed.stderr))[-20_000:]
            (log_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
            (log_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
            if completed.returncode != 0:
                error_msg = (stderr or stdout or f"process exited with {completed.returncode}")[:2000]

            # Extract patch from eval trace (BAGEL runtime edits files in
            # internal sandboxed workspaces, so wm.final_diff on the top-level
            # clone misses them).  Fall back to top-level diff when no trace.
            diff = _extract_clean_patch(eval_trace_path)
            if not diff:
                diff = wm.final_diff(workspace.root, base_ref=workspace.initial_commit)
            (workspace.run_dir / "final.patch").write_text(diff, encoding="utf-8")
        except Exception as exc:
            error_msg = str(exc)
            if workspace is not None:
                try:
                    log_dir = workspace.run_dir / "external_cli_logs"
                    log_dir.mkdir(parents=True, exist_ok=True)
                    (log_dir / "error.txt").write_text(error_msg, encoding="utf-8")
                    diff = wm.final_diff(workspace.root, base_ref=workspace.initial_commit)
                    (workspace.run_dir / "final.patch").write_text(diff, encoding="utf-8")
                except Exception:
                    diff = ""

        prediction = {
            "instance_id": task.task_id,
            "model_name_or_path": agent.name,
            "model_patch": diff,
        }
        elapsed = time.time() - started
        task_record = {
            "run_id": run_id,
            "task_index": task_index,
            "total_tasks": total_tasks,
            "task_id": task.task_id,
            "instance_id": task.task_id,
            "agent": agent.name,
            "external_cli": True,
            "phase": "phase_c_bagel_cli_blackbox",
            "command": command_record,
            "returncode": returncode,
            "timeout": timed_out,
            "error": error_msg[:1000] if error_msg else "",
            "wall_clock_time": elapsed,
            "patch_chars": len(diff),
            "patch_changed_lines": _changed_line_count(diff),
            "repo_path": str(task.repo_path),
            "base_commit": task.base_commit,
            "base_commit_verified": base_commit_verified,
            "report_path": str(workspace.run_dir) if workspace else None,
            "prompt_path": str((workspace.run_dir / "external_cli_logs" / "prompt.txt")) if workspace else None,
            "stdout_path": str((workspace.run_dir / "external_cli_logs" / "stdout.txt")) if workspace else None,
            "stderr_path": str((workspace.run_dir / "external_cli_logs" / "stderr.txt")) if workspace else None,
            "oracle_policy": "problem_statement_only",
        }
        failure_record = None
        if error_msg or timed_out or returncode not in (0, None):
            failure_record = {
                "instance_id": task.task_id,
                "stage": "phase_c_generation",
                "returncode": returncode,
                "timeout": timed_out,
                "error": error_msg[:2000],
                "patch_chars": len(diff),
                "report_path": task_record["report_path"],
            }
        return prediction, task_record, failure_record

    def _safe_env(self, agent: ExternalCLIAgent) -> dict[str, str]:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
        for key in agent.env_allowlist:
            if key in os.environ:
                env[key] = os.environ[key]
        env.update(agent.env)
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

    @staticmethod
    def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, sort_keys=True, default=str) + "\n")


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


def _swebench_prompt(task: CodingTask) -> str:
    return (
        "You are running inside an isolated SWE-bench repository checkout. "
        "Fix the issue described below by editing the repository source files. "
        "Do not use oracle patches, do not modify benchmark tests, and leave the "
        "repository with the fix applied.\n\n"
        "PR description:\n"
        f"{task.description}"
    )


def _format_arg(
    arg: str,
    prompt: str,
    task: CodingTask,
    agent: ExternalCLIAgent,
    *,
    workspace: Path | None = None,
    run_dir: Path | None = None,
    prompt_path: Path | None = None,
    eval_trace_path: Path | None = None,
) -> str:
    return (
        arg.replace("{prompt}", prompt)
        .replace("{task_id}", task.task_id)
        .replace("{agent}", agent.name)
        .replace("{workspace}", str(workspace or ""))
        .replace("{run_dir}", str(run_dir or ""))
        .replace("{prompt_path}", str(prompt_path or ""))
        .replace("{eval_trace_path}", str(eval_trace_path or ""))
    )


def _redact(text: str) -> str:
    redacted = text
    for marker in SECRET_PATTERNS:
        if marker.lower() in redacted.lower():
            redacted = redacted.replace(marker, "[REDACTED]")
    return redacted


def _changed_line_count(diff: str) -> int:
    return sum(1 for line in diff.splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++", "---")))


def _load_prediction_instance_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    completed: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("instance_id"):
            completed.add(str(row["instance_id"]))
    return completed


def _count_jsonl_rows(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _extract_clean_patch(eval_trace_path: Path) -> str:
    """Read the BAGEL runtime's final_patch from its eval trace and strip
    sandbox / infrastructure noise so only real source changes remain."""
    if not eval_trace_path.exists():
        return ""
    try:
        trace = json.loads(eval_trace_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    raw_patch = trace.get("final_patch") or ""
    if not raw_patch:
        return ""
    # Drop per-file hunk blocks that touch infrastructure paths.
    _SKIP_PREFIXES = (".sandbox_profiles/", "runs/", ".bagel/")
    blocks: list[str] = []
    current: list[str] = []
    skip = False
    for line in raw_patch.splitlines():
        if line.startswith("diff --git "):
            if current and not skip:
                blocks.append("\n".join(current))
            current = [line]
            # extract the a/ path
            m = re.match(r"diff --git a/(.+?) b/", line)
            fname = m.group(1) if m else ""
            skip = any(fname.startswith(p) for p in _SKIP_PREFIXES)
        else:
            current.append(line)
    if current and not skip:
        blocks.append("\n".join(current))
    return "\n".join(blocks)


def _safe_token(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in value)[:120]


def _base_commit_verified(workspace: Path, base_commit: str | None, initial_commit: str) -> bool:
    if not base_commit:
        return True
    result = subprocess.run(
        ["git", "rev-parse", f"{initial_commit}^"],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode != 0:
        return False
    parent = result.stdout.strip()
    return parent.startswith(base_commit) or base_commit.startswith(parent)
