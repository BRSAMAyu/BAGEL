from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def load_swebench_multimodal(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
) -> list[CodingTask]:
    tasks: list[CodingTask] = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        tasks.append(_swebench_multimodal_to_task(row, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks


def _swebench_multimodal_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    instance_id = str(row.get("instance_id") or row.get("task_id", "swebench_multi_unknown"))
    repo = row.get("repo") or ""
    repo_path = row.get("repo_path") or defaults.get("repo_path", ".")
    base_commit = row.get("base_commit") or defaults.get("base_commit")
    problem_statement = row.get("problem_statement") or row.get("description") or ""

    visual_elements = row.get("visual_elements") or []
    image_urls = []
    for elem in visual_elements:
        url = elem.get("image_url") or elem.get("url") or ""
        if url:
            image_urls.append(Path(url))

    multimodal_assets: dict[str, list[Path]] | None = None
    if image_urls:
        multimodal_assets = {"screenshots": image_urls}

    fail_to_pass = row.get("FAIL_TO_PASS") or row.get("fail_to_pass") or []
    pass_to_pass = row.get("PASS_TO_PASS") or row.get("pass_to_pass") or []
    test_patch = row.get("test_patch") or ""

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
            "source": "swebench_multimodal",
            "repo": repo,
            "raw": row,
            "visual_elements": visual_elements,
            "fail_to_pass": fail_to_pass,
            "pass_to_pass": pass_to_pass,
            "test_patch": test_patch,
        },
        multimodal_assets=multimodal_assets,
        benchmark_source="swebench_multimodal",
    )
