from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def load_webarena(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
) -> list[CodingTask]:
    payload = json.loads(source_path.read_text(encoding="utf-8"))
    items = payload if isinstance(payload, list) else payload.get("tasks", [payload])

    tasks: list[CodingTask] = []
    for item in items:
        tasks.append(_webarena_to_task(item, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks


def _webarena_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    task_id = str(row.get("task_id") or row.get("id", "webarena_unknown"))
    intent = row.get("intent") or row.get("task") or row.get("description") or ""
    sites = row.get("sites") or []
    evaluator_type = row.get("evaluator_type") or "string_match"
    eval_info = row.get("eval_info") or row.get("eval") or {}
    action_sequence = row.get("action_sequence") or row.get("actions") or []

    repo_path = defaults.get("repo_path", ".")

    site_env_vars = {
        "shopping": "SHOPPING",
        "reddit": "REDDIT",
        "gitlab": "GITLAB",
        "map": "MAP",
        "wikipedia": "WIKIPEDIA",
    }
    required_sites = {}
    for site in sites:
        site_lower = site.lower() if isinstance(site, str) else str(site)
        if site_lower in site_env_vars:
            required_sites[site_env_vars[site_lower]] = f"<{site_lower}>:PORT"

    return CodingTask(
        task_id=task_id,
        name=f"webarena_{task_id}",
        repo_path=Path(repo_path),
        test_command="echo 'webarena: use simulation validator'",
        description=str(intent),
        target_files=[],
        metadata={
            **defaults.get("metadata", {}),
            "source": "webarena",
            "sites": sites,
            "reference_actions": action_sequence,
            "evaluator_type": evaluator_type,
            "eval_info": eval_info,
            "raw": row,
        },
        benchmark_source="webarena",
        evaluation_spec={
            "type": "web_navigation",
            "evaluator_type": evaluator_type,
            "eval_info": eval_info,
            "required_sites": required_sites,
            "sites": sites,
        },
    )
