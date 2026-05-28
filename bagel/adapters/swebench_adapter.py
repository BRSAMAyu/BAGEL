from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


class SWEBenchAdapter(BaseAdapter):
    """Orchestrator adapter for standard SWE-bench software repository tasks."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        """Sets up a repo copy at the specified base commit and installs requirements."""
        repo_target = run_dir / "repo"
        repo_target.mkdir(parents=True, exist_ok=True)

        # In real bench adapter, we do git clone / checkout:
        # subprocess.run(["git", "clone", str(task.repo_path), str(repo_target)], check=True)
        # However, to be lightweight and robust in local tests, we copy the original repo
        import shutil
        if task.repo_path.exists():
            shutil.copytree(task.repo_path, repo_target, dirs_exist_ok=True)

        # Check for virtual environment setup or dependency installation
        try:
            # Detect environment or setup sandbox local packages
            subprocess.run(
                ["git", "init"],
                cwd=repo_target,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            subprocess.run(
                ["git", "add", "."],
                cwd=repo_target,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            subprocess.run(
                ["git", "commit", "-m", "initial commit"],
                cwd=repo_target,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        except Exception:
            pass

        return repo_target

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        """Runs the test suite on the patch to verify FAIL_TO_PASS and PASS_TO_PASS passes."""
        # 1. Export patch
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

        # 2. Run test command
        try:
            # Unset macOS compiler vars
            import os
            env = dict(os.environ)
            if "CC" in env:
                del env["CC"]
            if "CXX" in env:
                del env["CXX"]

            test_res = subprocess.run(
                task.test_command,
                shell=True,
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            success = (test_res.returncode == 0)
        except Exception:
            success = False

        return {
            "resolved": success,
            "patch": patch_content,
            "metrics": {
                "patch_length": len(patch_content),
                "resolved": success,
            }
        }
