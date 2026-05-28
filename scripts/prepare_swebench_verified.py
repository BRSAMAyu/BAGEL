#!/usr/bin/env python3
"""Download and prepare SWE-bench Verified pilot tasks.

Downloads princeton-nlp/SWE-bench_Verified from HuggingFace,
selects a diverse subset of tasks, and creates the task suite.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = ROOT / "benchmarks"
SWEBENCH_DIR = BENCHMARKS_DIR / "swebench_verified"


def download_swebench_verified():
    """Download SWE-bench Verified dataset from HuggingFace."""
    SWEBENCH_DIR.mkdir(parents=True, exist_ok=True)
    jsonl_path = SWEBENCH_DIR / "swebench_verified.jsonl"

    if jsonl_path.exists():
        print(f"SWE-bench Verified already downloaded: {jsonl_path}")
        return jsonl_path

    print("Downloading SWE-bench Verified from HuggingFace...")
    try:
        subprocess.run([
            sys.executable, "-m", "datasets", "load_dataset",
            "princeton-nlp/SWE-bench_Verified",
            "--cache-dir", str(SWEBENCH_DIR / ".cache"),
        ], check=True, capture_output=True, text=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        # Fallback: try direct download
        print("Trying direct download via huggingface_hub...")
        try:
            subprocess.run([
                sys.executable, "-c",
                "from huggingface_hub import hf_hub_download; "
                "import json, sys; "
                "path = hf_hub_download('princeton-nlp/SWE-bench_Verified', 'data/swe-bench_verified.jsonl'); "
                "import shutil; shutil.copy2(path, sys.argv[1])",
                str(jsonl_path),
            ], check=True, capture_output=True, text=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            print("ERROR: Install huggingface_hub: pip install huggingface_hub")
            print("Or manually download from: https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified")
            return None

    if jsonl_path.exists():
        count = sum(1 for _ in open(jsonl_path))
        print(f"Downloaded {count} tasks to {jsonl_path}")
        return jsonl_path

    return None


def select_pilot_tasks(jsonl_path: Path, max_tasks: int = 25):
    """Select diverse pilot tasks from SWE-bench Verified."""
    tasks = []
    with open(jsonl_path) as f:
        for line in f:
            if line.strip():
                tasks.append(json.loads(line))

    print(f"Total tasks: {len(tasks)}")

    # Group by repo
    by_repo: dict[str, list[dict]] = {}
    for t in tasks:
        repo = t.get("repo", "unknown")
        by_repo.setdefault(repo, []).append(t)

    print(f"Repos: {len(by_repo)}")
    for repo, items in sorted(by_repo.items(), key=lambda x: -len(x[1])):
        print(f"  {repo}: {len(items)} tasks")

    # Select diverse subset: pick up to 3 per repo, prioritize repos we have cloned
    cloned_repos = {"django/django", "pallets/flask", "psf/requests", "sympy/sympy",
                    "scikit-learn/scikit-learn", "matplotlib/matplotlib"}
    selected: list[dict] = []

    # First: tasks from repos we already have cloned
    for repo in cloned_repos:
        repo_tasks = by_repo.get(repo, [])
        for t in repo_tasks[:3]:
            selected.append(t)

    # Then: fill remaining from other repos
    per_repo = max(1, (max_tasks - len(selected)) // max(1, len(by_repo) - len(cloned_repos)))
    for repo, repo_tasks in by_repo.items():
        if repo in cloned_repos:
            continue
        for t in repo_tasks[:per_repo]:
            if len(selected) >= max_tasks:
                break
            selected.append(t)
        if len(selected) >= max_tasks:
            break

    print(f"\nSelected {len(selected)} pilot tasks from {len(set(t['repo'] for t in selected))} repos")
    return selected


def create_suite(tasks: list[dict]):
    """Convert SWE-bench tasks to BAGEL format."""
    suite_path = SWEBENCH_DIR / "swebench_verified_pilot_suite.json"
    bagel_tasks = []

    for t in tasks:
        instance_id = t.get("instance_id", t.get("task_id", "unknown"))
        repo = t.get("repo", "unknown")
        # Map repo to local path
        repo_local = f"examples/swebench_repos/{repo.split('/')[-1]}"
        base_commit = t.get("base_commit", "")
        problem = t.get("problem_statement", "")[:200]
        fail_to_pass = t.get("FAIL_TO_PASS", [])
        pass_to_pass = t.get("PASS_TO_PASS", [])
        patch = t.get("patch", "")
        test_patch = t.get("test_patch", "")
        version = t.get("version", "")

        bagel_tasks.append({
            "task_id": instance_id,
            "name": f"SWE-bench Verified: {instance_id}",
            "repo_path": repo_local,
            "test_command": "python -m pytest -xvs",
            "description": problem,
            "target_files": t.get("files_changed", []),
            "target_symbol": None,
            "success_pattern": "passed",
            "base_commit": base_commit,
            "metadata": {
                "split": "swebench_verified_pilot",
                "source": "swebench_verified",
                "repo": repo,
                "version": version,
                "FAIL_TO_PASS": fail_to_pass,
                "PASS_TO_PASS": pass_to_pass,
                "gold_patch": patch,
                "test_patch": test_patch,
            },
        })

    suite_path.write_text(json.dumps({"tasks": bagel_tasks}, indent=2))
    print(f"Written {len(bagel_tasks)} tasks to {suite_path}")

    # Create config
    config = f"""\
suite_id: swebench_verified_pilot
description: >
  SWE-bench Verified Pilot: real GitHub issues from diverse open-source projects.

sources:
  - name: swebench_verified
    format: bagel_json
    path: ../benchmarks/swebench_verified/swebench_verified_pilot_suite.json

agents:
  - name: bagel_full
    kind: bagel_full
    budget_iterations: 5
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
  - name: bagel_no_probe
    kind: bagel_no_probe
    budget_iterations: 3
  - name: bagel_no_safe_revision
    kind: bagel_no_safe_revision
    budget_iterations: 3
  - name: bagel_linear_evidence
    kind: bagel_linear_evidence
    budget_iterations: 3

output: runs/swebench_verified_pilot_report.json
"""
    config_path = ROOT / "configs" / "swebench_verified_pilot.yaml"
    config_path.write_text(config)
    print(f"Written config to {config_path}")


def main():
    jsonl_path = download_swebench_verified()
    if not jsonl_path:
        return 1

    tasks = select_pilot_tasks(jsonl_path, max_tasks=25)
    create_suite(tasks)
    return 0


if __name__ == "__main__":
    exit(main())
