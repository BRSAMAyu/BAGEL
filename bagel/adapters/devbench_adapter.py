from __future__ import annotations

import subprocess
import shutil
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


_TEST_RUNNERS: dict[str, str] = {
    "python": "python -m pytest -q",
    "java": "./gradlew test",
    "javascript": "npx jest --no-coverage",
    "typescript": "npx jest --no-coverage",
    "c++": "ctest --output-on-failure",
    "c": "ctest --output-on-failure",
}

_COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "runs", "node_modules", "swebench_repos", "ratty", ".DS_Store",
)


class DevBenchAdapter(BaseAdapter):
    """Adapter for DevBench: full lifecycle 5-stage evaluation."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = run_dir / "repo"
        workspace.mkdir(parents=True, exist_ok=True)

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        raw = metadata.get("raw", {})

        if task.repo_path.exists():
            shutil.copytree(task.repo_path, workspace, dirs_exist_ok=True, ignore=_COPY_IGNORE)

        stages_dir = workspace / ".bagel" / "stages"
        stages_dir.mkdir(parents=True, exist_ok=True)

        stages = raw.get("stages") or {}
        for stage_name, stage_data in stages.items():
            if isinstance(stage_data, dict):
                stage_file = stages_dir / f"{stage_name}.md"
                content = stage_data.get("input") or stage_data.get("description") or ""
                stage_file.write_text(str(content), encoding="utf-8")

        if task.multimodal_assets:
            uml_dir = workspace / ".bagel" / "uml"
            uml_dir.mkdir(parents=True, exist_ok=True)
            for asset_type, paths in task.multimodal_assets.items():
                for i, p in enumerate(paths):
                    target = uml_dir / f"{asset_type}_{i}.mmd"
                    target.write_text(str(p), encoding="utf-8")

        self._init_git(workspace)
        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        patch_content = self._get_diff(workspace)
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        stage = task.stage or metadata.get("stage", "")
        eval_method = metadata.get("eval_method") or "test_pass_rate"
        language = metadata.get("language", "python")

        if eval_method == "llm_judge":
            stage_score = self._llm_judge_eval(workspace, task)
        elif eval_method == "coverage":
            stage_score = self._coverage_eval(workspace, task, language)
        else:
            stage_score = self._test_pass_eval(workspace, task, language)

        return {
            "resolved": stage_score >= 0.5,
            "patch": patch_content,
            "metrics": {
                "stage": stage,
                "eval_method": eval_method,
                "stage_score": stage_score,
                "patch_length": len(patch_content),
            },
        }

    def _test_pass_eval(self, workspace: Path, task: CodingTask, language: str) -> float:
        cmd = task.test_command or _TEST_RUNNERS.get(language, "python -m pytest -q")
        try:
            res = subprocess.run(
                cmd, shell=True, cwd=workspace,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            return 1.0 if res.returncode == 0 else 0.0
        except Exception:
            return 0.0

    def _coverage_eval(self, workspace: Path, task: CodingTask, language: str) -> float:
        language = language.lower().replace("typescript", "javascript")
        if language in ("javascript",):
            cmd = "npx jest --coverage --coverageReporters=text-summary"
        elif language in ("python",):
            cmd = "python -m pytest --cov --cov-report=term-missing -q"
        elif language in ("java",):
            cmd = "./gradlew jacocoTestReport"
        else:
            cmd = task.test_command

        try:
            res = subprocess.run(
                cmd, shell=True, cwd=workspace,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            output = res.stdout + res.stderr
            if "%" in output:
                for part in output.split():
                    if "%" in part:
                        try:
                            return float(part.replace("%", "").strip()) / 100.0
                        except ValueError:
                            continue
            return 1.0 if res.returncode == 0 else 0.0
        except Exception:
            return 0.0

    def _llm_judge_eval(self, workspace: Path, task: CodingTask) -> float:
        return 0.5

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
