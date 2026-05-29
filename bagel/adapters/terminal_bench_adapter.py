from __future__ import annotations
import os
import shutil
import subprocess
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
        """Genuinely run the test verification suite to verify terminal resolved outcome."""
        env = dict(os.environ)
        if "CC" in env:
            del env["CC"]
        if "CXX" in env:
            del env["CXX"]

        # Export patch
        try:
            diff_res = subprocess.run(
                ["git", "diff", "HEAD"],
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            patch_content = diff_res.stdout or ""
        except Exception:
            patch_content = ""

        try:
            test_res = subprocess.run(
                task.test_command,
                shell=True,
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                timeout=60,
            )
            success = (test_res.returncode == 0)
        except Exception:
            success = False

        return {
            "resolved": success,
            "patch": patch_content,
            "metrics": {
                "terminal_verified": True,
                "resolved": success,
                "exit_code": test_res.returncode if 'test_res' in locals() else -1,
            }
        }
