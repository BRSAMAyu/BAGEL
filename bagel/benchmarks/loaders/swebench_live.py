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
    language = row.get("language") or "python"
    platform = row.get("platform") or "linux"

    fail_to_pass = row.get("FAIL_TO_PASS") or row.get("fail_to_pass") or []
    pass_to_pass = row.get("PASS_TO_PASS") or row.get("pass_to_pass") or []
    test_patch = row.get("test_patch") or ""

    docker_image = _get_docker_image(instance_id, platform)

    return CodingTask(
        task_id=instance_id,
        name=instance_id,
        repo_path=Path(repo_path),
        test_command=defaults.get("test_command", "python -m pytest -q"),
        description=str(problem_statement),
        target_files=row.get("target_files") or defaults.get("target_files") or [],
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
            "platform": platform,
        },
        benchmark_source="swebench_live",
        evaluation_spec={
            "docker_image": docker_image,
            "platform": platform,
            "prediction_format": "model_patch",
        },
    )


def _get_docker_image(instance_id: str, platform: str = "linux") -> str:
    med = "x86_64" if platform == "linux" else "win"
    name = instance_id.replace("__", "_1776_").lower()
    return f"starryzhang/sweb.eval.{med}.{name}"
