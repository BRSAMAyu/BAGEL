from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


class DiagnosticAdapter(BaseAdapter):
    """Lightweight adapter for generated diagnostic tasks.

    Diagnostic tasks are synthetic metadata records. They must not copy the
    current repository into every run directory; doing so can dominate storage
    and invalidate timing/cost measurements before real experiments even start.
    """

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = run_dir / "repo"
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / ".bagel_task.json").write_text(task.model_dump_json(indent=2), encoding="utf-8")
        for rel in task.target_files:
            path = workspace / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_text(_initial_file_content(task), encoding="utf-8")
        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        patch_path = workspace / "final.patch"
        patch = patch_path.read_text(encoding="utf-8") if patch_path.exists() else ""
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        return {
            "resolved": bool(metadata.get("dry_run_resolved", False)),
            "patch": patch,
            "metrics": {
                "source": metadata.get("source", task.benchmark_source or "diagnostic"),
                "category": metadata.get("category"),
                "patch_length": len(patch),
                "diagnostic_adapter": True,
            },
        }


def _initial_file_content(task: CodingTask) -> str:
    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    variant = metadata.get("variant_data", {}) if isinstance(metadata.get("variant_data"), dict) else {}
    func = variant.get("func", "target")
    return (
        f'"""Diagnostic task {task.task_id}."""\n\n'
        f"def {func}(*args, **kwargs):\n"
        "    raise NotImplementedError('diagnostic scaffold')\n"
    )
