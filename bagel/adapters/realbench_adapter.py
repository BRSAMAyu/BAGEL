from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


_COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "runs", "node_modules", "swebench_repos", "ratty", ".DS_Store",
)


class RealBenchAdapter(BaseAdapter):
    """Adapter for RealBench: repo-level generation with UML alignment."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = run_dir / "repo"
        workspace.mkdir(parents=True, exist_ok=True)

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        repo_url = metadata.get("repo_url", "")
        raw = metadata.get("raw", {})

        if task.repo_path.exists():
            shutil.copytree(task.repo_path, workspace, dirs_exist_ok=True, ignore=_COPY_IGNORE)
        elif repo_url:
            try:
                subprocess.run(
                    ["git", "clone", repo_url, str(workspace)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=True,
                )
            except Exception:
                pass

        if task.multimodal_assets:
            uml_dir = workspace / ".bagel" / "uml"
            uml_dir.mkdir(parents=True, exist_ok=True)
            for asset_type, paths in task.multimodal_assets.items():
                for i, p in enumerate(paths):
                    content = str(p)
                    target = uml_dir / f"{asset_type}_{i}.xmi"
                    if Path(content).exists():
                        shutil.copy2(content, target)
                    else:
                        target.write_text(content, encoding="utf-8")

        self._init_git(workspace)
        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        patch_content = self._get_diff(workspace)
        test_result = self._run_tests(workspace, task.test_command)
        uml_score = self._check_uml_alignment(workspace, task)

        return {
            "resolved": test_result["passed"] and uml_score >= 0.6,
            "patch": patch_content,
            "metrics": {
                "test_passed": test_result["passed"],
                "test_output": test_result.get("output", ""),
                "uml_alignment_score": uml_score,
                "patch_length": len(patch_content),
            },
        }

    def _init_git(self, workspace: Path) -> None:
        try:
            subprocess.run(["git", "init"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.email", "bagel@example.invalid"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.name", "BAGEL"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "add", "."], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "commit", "-m", "initial"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    def _get_diff(self, workspace: Path) -> str:
        try:
            res = subprocess.run(
                ["git", "diff", "HEAD"], cwd=workspace,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            )
            return res.stdout or ""
        except Exception:
            return ""

    def _run_tests(self, workspace: Path, test_command: str) -> dict[str, Any]:
        try:
            res = subprocess.run(
                test_command, shell=True, cwd=workspace,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            return {"passed": res.returncode == 0, "output": res.stdout[:2000]}
        except Exception as e:
            return {"passed": False, "output": str(e)}

    def _check_uml_alignment(self, workspace: Path, task: CodingTask) -> float:
        raw = task.metadata.get("raw", {}) if isinstance(task.metadata, dict) else {}
        reference_files = raw.get("reference_files") or []
        if not reference_files:
            return 1.0

        matched = sum(1 for f in reference_files if (workspace / f).exists())
        return matched / len(reference_files)
