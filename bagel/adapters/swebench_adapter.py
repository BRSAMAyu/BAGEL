from __future__ import annotations
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


_COPY_IGNORE = shutil.ignore_patterns(
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "runs",
    "node_modules",
    "swebench_repos",
    "ratty",
    ".DS_Store",
)


class SWEBenchAdapter(BaseAdapter):
    """Orchestrator adapter for standard SWE-bench software repository tasks."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        """Sets up a repo copy at the specified base commit and installs requirements."""
        repo_target = run_dir / "repo"
        repo_target.mkdir(parents=True, exist_ok=True)

        if task.repo_path.exists():
            shutil.copytree(task.repo_path, repo_target, dirs_exist_ok=True, ignore=_COPY_IGNORE)

        # Retrieve base_commit and test_patch if any
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        raw_meta = metadata.get("raw", {}) if isinstance(metadata, dict) else {}
        base_commit = metadata.get("base_commit") or raw_meta.get("base_commit")
        test_patch = metadata.get("test_patch") or raw_meta.get("test_patch")

        try:
            subprocess.run(["git", "init"], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.email", "bagel@example.invalid"], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "config", "user.name", "BAGEL Adapter"], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "add", "."], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            if base_commit:
                subprocess.run(["git", "checkout", str(base_commit)], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                
            if test_patch:
                patch_file = repo_target / "test_patch.patch"
                patch_file.write_text(test_patch, encoding="utf-8")
                subprocess.run(["git", "apply", "test_patch.patch"], cwd=repo_target, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                patch_file.unlink(missing_ok=True)
        except Exception:
            pass

        return repo_target

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        """Runs the test suite on the patch to verify FAIL_TO_PASS and PASS_TO_PASS passes."""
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

        # Extract FAIL_TO_PASS and PASS_TO_PASS from metadata
        raw_meta = task.metadata.get("raw", {}) if isinstance(task.metadata, dict) else {}
        flat_meta = task.metadata if isinstance(task.metadata, dict) else {}
        
        fail_to_pass = flat_meta.get("fail_to_pass") or raw_meta.get("FAIL_TO_PASS") or raw_meta.get("fail_to_pass") or []
        pass_to_pass = flat_meta.get("pass_to_pass") or raw_meta.get("PASS_TO_PASS") or raw_meta.get("pass_to_pass") or []

        if isinstance(fail_to_pass, str):
            try:
                import json
                fail_to_pass = json.loads(fail_to_pass)
            except Exception:
                fail_to_pass = [fail_to_pass]
        if isinstance(pass_to_pass, str):
            try:
                import json
                pass_to_pass = json.loads(pass_to_pass)
            except Exception:
                pass_to_pass = [pass_to_pass]

        env = dict(os.environ)
        if "CC" in env:
            del env["CC"]
        if "CXX" in env:
            del env["CXX"]

        def run_single_test(test_case: str) -> bool:
            venv_pytest = workspace / ".venv" / "bin" / "pytest"
            pytest_cmd = str(venv_pytest) if venv_pytest.exists() else "pytest"
            cmd = f"{pytest_cmd} {test_case}"
            try:
                res = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=workspace,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=env,
                    timeout=60,
                )
                return res.returncode == 0
            except Exception:
                return False

        # Run FAIL_TO_PASS individually
        ftp_pass = sum(1 for t in fail_to_pass if run_single_test(t))
        # Run PASS_TO_PASS individually
        ptp_pass = sum(1 for t in pass_to_pass if run_single_test(t))

        resolved = False
        partial = False
        failed = False

        if not fail_to_pass and not pass_to_pass:
            # Fallback to standard base test command if list metadata is empty
            try:
                test_res = subprocess.run(
                    task.test_command,
                    shell=True,
                    cwd=workspace,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=env,
                )
                resolved = (test_res.returncode == 0)
            except Exception:
                resolved = False
            failed = not resolved
        else:
            resolved = (ftp_pass == len(fail_to_pass)) and (ptp_pass == len(pass_to_pass))
            partial = ftp_pass > 0 and not resolved
            failed = ftp_pass == 0

        return {
            "resolved": resolved,
            "patch": patch_content,
            "metrics": {
                "patch_length": len(patch_content),
                "resolved": resolved,
                "partial": partial,
                "failed": failed,
                "fail_to_pass_resolved": (ftp_pass == len(fail_to_pass)) if fail_to_pass else True,
                "pass_to_pass_resolved": (ptp_pass == len(pass_to_pass)) if pass_to_pass else True,
                "ftp_passed": ftp_pass,
                "ftp_total": len(fail_to_pass),
                "ptp_passed": ptp_pass,
                "ptp_total": len(pass_to_pass),
            }
        }
