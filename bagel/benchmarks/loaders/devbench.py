from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


_STAGES = ["design", "setup", "implement", "acceptance_test", "unit_test"]


def load_devbench(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
) -> list[CodingTask]:
    payload = json.loads(source_path.read_text(encoding="utf-8"))
    items = payload["tasks"] if isinstance(payload, dict) and "tasks" in payload else payload
    if isinstance(items, dict):
        items = [items]

    tasks: list[CodingTask] = []
    for item in items:
        tasks.extend(_devbench_to_tasks(item, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks[:limit] if limit else tasks


def _devbench_to_tasks(row: dict[str, Any], defaults: dict[str, Any]) -> list[CodingTask]:
    task_id = str(row.get("task_id") or row.get("id", "devbench_unknown"))
    language = row.get("language") or "python"
    repo_name = row.get("repo_name") or row.get("name", "devbench_project")
    repo_path = row.get("repo_path") or defaults.get("repo_path", ".")

    stages = row.get("stages") or {}
    prd = row.get("prd") or row.get("requirements") or ""
    uml = row.get("uml") or row.get("uml_mermaid") or ""

    combined_desc = prd
    if uml:
        combined_desc += f"\n\n## UML Diagram (Mermaid)\n```mermaid\n{uml}\n```"

    impl_stage = stages.get("implement") or stages.get("implementation") or {}
    test_command = impl_stage.get("test_command") or defaults.get("test_command", "python -m pytest -q")

    all_target_files: list[str] = []
    for stage_data in stages.values():
        if isinstance(stage_data, dict):
            files = stage_data.get("expected_output") or stage_data.get("target_files") or []
            if isinstance(files, list):
                all_target_files.extend(str(f) for f in files)

    tasks: list[CodingTask] = []
    for stage_name in _STAGES:
        stage_data = stages.get(stage_name) or {}
        if not stage_data:
            continue

        stage_input = stage_data.get("input") or stage_data.get("description") or ""
        eval_method = stage_data.get("eval_method") or "test_pass_rate"

        stage_description = f"## Stage: {stage_name}\n\n{combined_desc}\n\n### Stage Input\n{stage_input}"

        multimodal_assets: dict[str, list[Path]] | None = None
        if stage_name == "design" and uml:
            multimodal_assets = {"uml_mermaid": [Path("uml.mmd")]}

        tasks.append(CodingTask(
            task_id=f"{task_id}__{stage_name}",
            name=f"{repo_name}/{stage_name}",
            repo_path=Path(repo_path),
            test_command=stage_data.get("test_command") or test_command,
            description=stage_description,
            target_files=list(set(all_target_files)),
            metadata={
                **defaults.get("metadata", {}),
                "source": "devbench",
                "language": language,
                "repo_name": repo_name,
                "stage": stage_name,
                "eval_method": eval_method,
                "raw": row,
            },
            multimodal_assets=multimodal_assets,
            benchmark_source="devbench",
            stage=stage_name,
            evaluation_spec={"eval_method": eval_method, "language": language},
        ))

    if not tasks:
        tasks.append(CodingTask(
            task_id=task_id,
            name=repo_name,
            repo_path=Path(repo_path),
            test_command=test_command,
            description=combined_desc,
            metadata={
                **defaults.get("metadata", {}),
                "source": "devbench",
                "language": language,
                "raw": row,
            },
            benchmark_source="devbench",
        ))

    return tasks
