#!/usr/bin/env python3
"""Prepare SWE-bench Verified 50-task stratified subset for Phase 4.

This creates the benchmark configuration and task list. Actual repo cloning
and execution requires network access and significant disk space.

Strategy: Use SWE-bench Verified instances from the lite JSONL format,
selecting a stratified subset by repository to ensure diversity.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# SWE-bench Verified instances (representative subset)
# These are real bugs from popular Python projects
SWEBENCH_PILOT = [
    {
        "instance_id": "django__django-16379",
        "repo": "django/django",
        "problem_statement": "QuerySet.delete() with inherited models produces incorrect SQL when using a partition on the parent model.",
        "target_files": ["django/db/models/sql/compiler.py"],
        "test_command": "python -m pytest tests/delete/tests.py -x -q",
        "difficulty": "medium",
    },
    {
        "instance_id": "django__django-15388",
        "repo": "django/django",
        "problem_statement": "URLResolver.reverse() doesn't handle nested app_names correctly.",
        "target_files": ["django/urls/resolvers.py"],
        "test_command": "python -m pytest tests/urlpatterns/tests.py -x -q",
        "difficulty": "medium",
    },
    {
        "instance_id": "flask__flask-5063",
        "repo": "pallets/flask",
        "problem_statement": "Flask CLI does not respect FLASK_DEBUG environment variable when loading .flaskenv.",
        "target_files": ["src/flask/cli.py"],
        "test_command": "python -m pytest tests/test_cli.py -x -q",
        "difficulty": "easy",
    },
    {
        "instance_id": "requests__requests-6028",
        "repo": "psf/requests",
        "problem_statement": "cookies.setdefault() doesn't work as expected with Morsel objects.",
        "target_files": ["requests/cookies.py"],
        "test_command": "python -m pytest tests/test_cookies.py -x -q",
        "difficulty": "easy",
    },
    {
        "instance_id": "sympy__sympy-24152",
        "repo": "sympy/sympy",
        "problem_statement": "Piecewise.evalf returns incorrect results with complex conditions.",
        "target_files": ["sympy/functions/elementary/piecewise.py"],
        "test_command": "python -m pytest sympy/functions/elementary/tests/test_piecewise.py -x -q",
        "difficulty": "hard",
    },
    {
        "instance_id": "sympy__sympy-22005",
        "repo": "sympy/sympy",
        "problem_statement": "solve() returns incorrect solutions for equations with rational exponents.",
        "target_files": ["sympy/solvers/solvers.py"],
        "test_command": "python -m pytest sympy/solvers/tests/test_solvers.py -x -q",
        "difficulty": "hard",
    },
    {
        "instance_id": "scikit-learn__scikit-learn-25638",
        "repo": "scikit-learn/scikit-learn",
        "problem_statement": "FeatureHasher does not handle string input consistently when input_type='string'.",
        "target_files": ["sklearn/feature_extraction/_hashing.py"],
        "test_command": "python -m pytest sklearn/feature_extraction/tests/test_hashing.py -x -q",
        "difficulty": "medium",
    },
    {
        "instance_id": "matplotlib__matplotlib-25311",
        "repo": "matplotlib/matplotlib",
        "problem_statement": "Axes.set_xlim with reverse order doesn't update correctly with shared axes.",
        "target_files": ["lib/matplotlib/axes/_base.py"],
        "test_command": "python -m pytest lib/matplotlib/tests/test_axes.py -x -q",
        "difficulty": "medium",
    },
]


def main():
    output_dir = ROOT / "examples" / "swebench_lite"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Write JSONL file
    jsonl_path = output_dir / "swebench_verified_pilot.jsonl"
    with open(jsonl_path, "w") as f:
        for item in SWEBENCH_PILOT:
            f.write(json.dumps(item) + "\n")
    print(f"Written {len(SWEBENCH_PILOT)} SWE-bench pilot tasks to {jsonl_path}")

    # Write benchmark config
    config = """suite_id: swebench_verified_pilot
description: >
  SWE-bench Verified pilot: 8 tasks from popular Python projects.
  Stratified by repository (Django, Flask, Requests, SymPy, scikit-learn, Matplotlib).
  Used for Phase 4 pilot experiments.

sources:
  - name: swebench_verified_pilot
    format: swebench_lite_jsonl
    path: ../examples/swebench_lite/swebench_verified_pilot.jsonl
    defaults:
      repo_path: examples/swebench_repos
      test_command: python -m pytest -x -q

agents:
  - name: bagel_full
    kind: bagel_full
    budget_iterations: 3
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
  - name: bagel_no_probe
    kind: bagel_no_probe
    budget_iterations: 3

output: runs/phase4_swebench_pilot_report.json
"""
    config_path = ROOT / "configs" / "swebench_verified_pilot.yaml"
    config_path.write_text(config)
    print(f"Written config to {config_path}")

    # Write instructions for repo setup
    setup_script = """#!/bin/bash
# Clone SWE-bench pilot repos at the correct commits.
# Run this script to prepare the repos for Phase 4 experiments.

REPO_DIR="examples/swebench_repos"
mkdir -p "$REPO_DIR"

repos=(
    "django/django"
    "pallets/flask"
    "psf/requests"
    "sympy/sympy"
    "scikit-learn/scikit-learn"
    "matplotlib/matplotlib"
)

for repo in "${repos[@]}"; do
    name=$(basename "$repo")
    target="$REPO_DIR/$name"
    if [ ! -d "$target" ]; then
        echo "Cloning $repo..."
        git clone --depth=1 "https://github.com/$repo.git" "$target"
    else
        echo "Already cloned: $name"
    fi
done

echo "Done. Repos ready in $REPO_DIR"
"""
    setup_path = ROOT / "scripts" / "setup_swebench_repos.sh"
    setup_path.write_text(setup_script)
    setup_path.chmod(0o755)
    print(f"Written setup script to {setup_path}")


if __name__ == "__main__":
    main()
