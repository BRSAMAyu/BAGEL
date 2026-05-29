from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def load_swebench_live(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
    *,
    split: str = "full",
    start_month: str | None = None,
    end_month: str | None = None,
    dataset: str | None = None,
) -> list[CodingTask]:
    tasks: list[CodingTask] = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not _passes_filters(row, start_month, end_month):
            continue
        tasks.append(_swebench_live_to_task(row, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks


def _passes_filters(row: dict[str, Any], start_month: str | None, end_month: str | None) -> bool:
    created = row.get("created_at") or row.get("pr_date") or ""
    if start_month and created < start_month:
        return False
    if end_month and created > end_month + "-31":
        return False
    return True


def _swebench_live_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    instance_id = str(row.get("instance_id") or row.get("task_id", "swebench_live_unknown"))
    repo = row.get("repo") or ""
    repo_path = row.get("repo_path") or defaults.get("repo_path", ".")
    base_commit = row.get("base_commit") or defaults.get("base_commit")
    problem_statement = row.get("problem_statement") or row.get("description") or ""

    # Derive language from repo name or explicit field
    language = row.get("language") or _infer_language(repo)

    # Prefer real docker_image from dataset, fall back to generated one
    docker_image = row.get("docker_image") or _get_docker_image(instance_id, "linux")

    # Real test commands from dataset
    test_cmds = row.get("test_cmds") or []
    test_command = test_cmds[0] if test_cmds else defaults.get("test_command", "python -m pytest -q")

    rebuild_cmds = row.get("rebuild_cmds") or []

    fail_to_pass = row.get("FAIL_TO_PASS") or row.get("fail_to_pass") or []
    pass_to_pass = row.get("PASS_TO_PASS") or row.get("pass_to_pass") or []
    test_patch = row.get("test_patch") or ""
    hints_text = row.get("hints_text") or row.get("all_hints_text") or ""
    log_parser = row.get("log_parser") or ""

    description = problem_statement
    if hints_text:
        description += f"\n\n## Hints\n{hints_text}"

    return CodingTask(
        task_id=instance_id,
        name=instance_id,
        repo_path=Path(repo_path),
        test_command=str(test_command),
        description=str(description),
        target_files=defaults.get("target_files") or [],
        base_commit=base_commit,
        metadata={
            **defaults.get("metadata", {}),
            "source": "swebench_live",
            "repo": repo,
            "raw": row,
            "fail_to_pass": fail_to_pass,
            "pass_to_pass": pass_to_pass,
            "test_patch": test_patch,
            "language": language,
            "test_cmds": test_cmds,
            "rebuild_cmds": rebuild_cmds,
            "log_parser": log_parser,
        },
        benchmark_source="swebench_live",
        evaluation_spec={
            "docker_image": docker_image,
            "platform": "linux",
            "prediction_format": "model_patch",
            "test_cmds": test_cmds,
            "rebuild_cmds": rebuild_cmds,
            "log_parser": log_parser,
        },
    )


def _infer_language(repo: str) -> str:
    if not repo:
        return "python"
    repo_lower = repo.lower()
    if "-js" in repo_lower or "/node" in repo_lower or "javascript" in repo_lower:
        return "javascript"
    if "-java" in repo_lower or "spring" in repo_lower:
        return "java"
    if "-go" in repo_lower or "go." in repo_lower:
        return "go"
    if "-rs" in repo_lower or "rust" in repo_lower:
        return "rust"
    if "-cpp" in repo_lower or "-c-" in repo_lower:
        return "cpp"
    return "python"


def _get_docker_image(instance_id: str, platform: str = "linux") -> str:
    med = "x86_64" if platform == "linux" else "win"
    name = instance_id.replace("__", "_1776_").lower()
    return f"starryzhang/sweb.eval.{med}.{name}"
