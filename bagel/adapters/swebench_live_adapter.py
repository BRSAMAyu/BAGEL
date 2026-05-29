from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.schemas.task import CodingTask


class SWEBenchLiveAdapter(SWEBenchAdapter):
    """Adapter for SWE-bench-Live: Docker-based evaluation with monthly updates."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = run_dir / "repo"
        workspace.mkdir(parents=True, exist_ok=True)

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        evaluation_spec = task.evaluation_spec or {}
        docker_image = evaluation_spec.get("docker_image", "")
        platform = evaluation_spec.get("platform", "linux")

        if task.repo_path.exists():
            import shutil
            shutil.copytree(task.repo_path, workspace, dirs_exist_ok=True)
        elif docker_image:
            self._setup_from_docker(docker_image, workspace, platform)
        else:
            repo_url = metadata.get("repo_url") or f"https://github.com/{metadata.get('repo', '')}"
            if repo_url and "://" in repo_url:
                try:
                    subprocess.run(
                        ["git", "clone", repo_url, str(workspace)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                    )
                except Exception:
                    pass

        base_commit = metadata.get("base_commit") or (metadata.get("raw", {}) or {}).get("base_commit")
        test_patch = metadata.get("test_patch") or (metadata.get("raw", {}) or {}).get("test_patch")

        self._init_git(workspace, base_commit, test_patch)
        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        result = super().extract_result(workspace, task)

        instance_id = task.task_id
        patch = result.get("patch", "")

        prediction = {instance_id: {"model_patch": patch, "model_name_or_path": "bagel"}}
        result["prediction"] = prediction
        result["metrics"]["instance_id"] = instance_id
        result["metrics"]["prediction_format"] = "model_patch"

        return result

    def _setup_from_docker(self, docker_image: str, workspace: Path, platform: str) -> None:
        try:
            subprocess.run(
                ["docker", "pull", docker_image],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300,
            )
            container_id = subprocess.run(
                ["docker", "create", docker_image],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            ).stdout.strip()

            if container_id:
                subprocess.run(
                    ["docker", "cp", f"{container_id}:/testbed/.", str(workspace)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                subprocess.run(["docker", "rm", container_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    def _init_git(self, workspace: Path, base_commit: str | None, test_patch: str | None) -> None:
        try:
            subprocess.run(["git", "init"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.email", "bagel@example.invalid"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.name", "BAGEL"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "add", "."], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "commit", "-m", "initial"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if base_commit:
                subprocess.run(["git", "checkout", str(base_commit)], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if test_patch:
                patch_file = workspace / "test_patch.patch"
                patch_file.write_text(test_patch, encoding="utf-8")
                subprocess.run(["git", "apply", "test_patch.patch"], cwd=workspace, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                patch_file.unlink(missing_ok=True)
        except Exception:
            pass
