from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def load_realbench(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
) -> list[CodingTask]:
    tasks: list[CodingTask] = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        tasks.append(_realbench_to_task(row, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks


def _realbench_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    task_id = str(row.get("task_id") or row.get("id", "realbench_unknown"))
    requirements = row.get("requirements") or row.get("problem_statement") or ""
    domain = row.get("domain", "unknown")
    repo_url = row.get("repo_url", "")
    repo_path = defaults.get("repo_path", ".")

    test_spec = row.get("test_spec") or {}
    if isinstance(test_spec, dict):
        commands = test_spec.get("commands", [])
        test_command = commands[0] if commands else defaults.get("test_command", "python -m pytest -q")
    else:
        test_command = str(test_spec) if test_spec else defaults.get("test_command", "python -m pytest -q")

    reference_files = row.get("reference_files") or row.get("target_files") or defaults.get("target_files") or []

    uml_package = row.get("uml_package_diagram") or row.get("uml_package") or ""
    uml_class = row.get("uml_class_diagram") or row.get("uml_class") or ""

    multimodal_assets: dict[str, list[Path]] | None = None
    if uml_package or uml_class:
        multimodal_assets = {}
        if uml_package:
            multimodal_assets["uml_package"] = [Path(uml_package)]
        if uml_class:
            multimodal_assets["uml_class"] = [Path(uml_class)]

    return CodingTask(
        task_id=task_id,
        name=row.get("name", task_id),
        repo_path=Path(repo_path),
        test_command=str(test_command),
        description=str(requirements),
        target_files=list(reference_files),
        metadata={
            **defaults.get("metadata", {}),
            "source": "realbench",
            "domain": domain,
            "repo_url": repo_url,
            "raw": row,
        },
        multimodal_assets=multimodal_assets,
        benchmark_source="realbench",
    )
