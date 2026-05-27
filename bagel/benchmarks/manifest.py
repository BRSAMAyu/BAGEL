from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field

from bagel.schemas.base import StrictBaseModel
from bagel.schemas.task import AgentConfig, CodingTask


class BenchmarkTaskSource(StrictBaseModel):
    name: str
    format: Literal["bagel_json", "bagel_jsonl", "swebench_lite_jsonl"] = "bagel_json"
    path: Path
    limit: int | None = None
    defaults: dict[str, Any] = Field(default_factory=dict)


class BenchmarkSuiteSpec(StrictBaseModel):
    suite_id: str
    description: str = ""
    sources: list[BenchmarkTaskSource]
    agents: list[AgentConfig]
    output: Path = Path("runs/benchmark_report.json")


def load_benchmark_suite(path: Path) -> tuple[list[CodingTask], list[AgentConfig], Path]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    spec = BenchmarkSuiteSpec.model_validate(data)
    tasks: list[CodingTask] = []
    for source in spec.sources:
        loaded = _load_source(source, path.parent)
        tasks.extend(loaded[: source.limit] if source.limit else loaded)
    return tasks, spec.agents, spec.output


def _load_source(source: BenchmarkTaskSource, base_dir: Path) -> list[CodingTask]:
    source_path = source.path if source.path.is_absolute() else base_dir / source.path
    if source.format == "bagel_json":
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        items = payload["tasks"] if isinstance(payload, dict) and "tasks" in payload else payload
        return [CodingTask.model_validate({**source.defaults, **item}) for item in items]
    if source.format == "bagel_jsonl":
        return [CodingTask.model_validate({**source.defaults, **json.loads(line)}) for line in source_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if source.format == "swebench_lite_jsonl":
        return [_swebench_to_task(json.loads(line), source.defaults) for line in source_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    raise ValueError(f"unsupported benchmark source format: {source.format}")


def _swebench_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    repo_path = row.get("repo_path") or defaults.get("repo_path")
    if not repo_path:
        raise ValueError("swebench_lite_jsonl source requires repo_path in each row or source defaults")
    test_command = row.get("test_command") or defaults.get("test_command") or "python -m pytest -q"
    target_files = row.get("target_files") or defaults.get("target_files") or []
    description = row.get("problem_statement") or row.get("description") or row.get("patch") or "SWE-bench task"
    return CodingTask(
        task_id=str(row.get("instance_id") or row.get("task_id")),
        name=str(row.get("instance_id") or row.get("repo") or "swebench_task"),
        repo_path=Path(repo_path),
        test_command=str(test_command),
        description=str(description),
        target_files=list(target_files),
        target_symbol=row.get("target_symbol") or defaults.get("target_symbol"),
        metadata={**defaults.get("metadata", {}), "source": "swebench_lite_jsonl", "raw": row},
    )
