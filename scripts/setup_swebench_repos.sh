#!/bin/bash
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
