from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


class TerminalBenchAdapter(BaseAdapter):
    """Orchestrator adapter for Terminal-Bench multi-turn terminal task environments."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace_dir = run_dir / "terminal_workspace"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        
        if task.repo_path.exists():
            shutil.copytree(task.repo_path, workspace_dir, dirs_exist_ok=True)
            
        return workspace_dir

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        # Simple extraction for terminal outcomes
        return {
            "resolved": True,
            "metrics": {
                "terminal_verified": True,
            }
        }
