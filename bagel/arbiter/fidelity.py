"""Fidelity metrics for counterfactual priming.

After a repair action generates a patch, compute_fidelity checks whether the
patch stays within the allowed change scope defined by the ProxyInterventionContract.
Low-fidelity mutations (those that touch files outside scope or violate frozen
context) must not trigger hard attribution.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from bagel.schemas.intervention import ProxyInterventionContract

# Default threshold below which a mutation is considered low-fidelity.
FIDELITY_THRESHOLD = 0.6


def extract_changed_files_from_patch(patch: str) -> list[str]:
    """Extract file paths changed by a unified diff patch."""
    files: list[str] = []
    # Match lines like: diff --git a/path/to/file.py b/path/to/file.py
    for match in re.finditer(r"^diff --git a/(.+?) b/(.+?)$", patch, re.MULTILINE):
        # Use the b/ (destination) path as the canonical changed file
        files.append(match.group(2))
    return files


def count_diff_lines_for_file(patch: str, filepath: str) -> int:
    """Count number of changed lines (additions + removals) for a specific file in a patch."""
    lines_changed = 0
    in_file = False
    for line in patch.splitlines():
        # Detect file boundary
        if line.startswith("diff --git"):
            in_file = f" b/{filepath}" in line or f" a/{filepath}" in line
            continue
        if not in_file:
            continue
        # Count additions and removals (skip hunk headers and context)
        if line.startswith("+") and not line.startswith("+++"):
            lines_changed += 1
        elif line.startswith("-") and not line.startswith("---"):
            lines_changed += 1
    return lines_changed


def _extract_path_like_contracts(api_contracts: list[str]) -> set[str]:
    """Extract concrete file-like contract references from frozen context."""
    frozen: set[str] = set()
    pattern = re.compile(r"(?<![\w/.-])([\w./-]+\.(?:py|js|ts|tsx|go|rs|java|c|cpp|h|json|yaml|yml|toml))(?![\w/.-])")
    for contract in api_contracts:
        for match in pattern.finditer(contract):
            frozen.add(match.group(1).lstrip("./"))
    return frozen


def compute_fidelity(
    patch: str,
    contract: ProxyInterventionContract,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """Compute fidelity of a generated patch against its intervention contract.

    Returns dict with:
    - unrelated_diff_rate: fraction of diff lines outside allowed scope
    - frozen_context_violation: 1.0 if any frozen file was changed, 0.0 otherwise
    - action_scope_excess: ratio of files changed vs allowed
    - overall_fidelity: 1.0 - max(unrelated_diff_rate, frozen_context_violation)
    - low_fidelity: True if overall_fidelity < threshold (0.6)
    """
    if not patch or not patch.strip():
        return {
            "unrelated_diff_rate": 0.0,
            "frozen_context_violation": 0.0,
            "action_scope_excess": 0.0,
            "overall_fidelity": 1.0,
            "low_fidelity": False,
        }

    changed_files = extract_changed_files_from_patch(patch)
    allowed_files = set(contract.allowed_change_scope.files)

    # Compute unrelated diff rate: fraction of changed files outside allowed scope
    if changed_files:
        unrelated_files = [f for f in changed_files if f not in allowed_files]
        unrelated_lines = sum(count_diff_lines_for_file(patch, f) for f in unrelated_files)
        total_lines = sum(count_diff_lines_for_file(patch, f) for f in changed_files)
        unrelated_diff_rate = unrelated_lines / max(1, total_lines)
    else:
        unrelated_diff_rate = 0.0

    # Check frozen context violation: did we touch files referenced in frozen context?
    frozen_violation = 0.0
    frozen_files = _extract_path_like_contracts(list(contract.frozen_context.api_contracts))
    if frozen_files and any(f in frozen_files and f not in allowed_files for f in changed_files):
        frozen_violation = 1.0
    # Check workspace_snapshot: if a frozen workspace was specified and we changed files
    # that are NOT in the allowed scope, that's a violation
    if contract.frozen_context.workspace_snapshot and changed_files:
        for f in changed_files:
            if f not in allowed_files:
                frozen_violation = 1.0
                break

    # Compute action scope excess: how many extra files beyond allowed
    if allowed_files and changed_files:
        extra_files = len(set(changed_files) - allowed_files)
        action_scope_excess = extra_files / max(1, len(allowed_files))
    elif changed_files and not allowed_files:
        action_scope_excess = 1.0
    else:
        action_scope_excess = 0.0

    overall_fidelity = 1.0 - max(unrelated_diff_rate, frozen_violation, action_scope_excess)
    overall_fidelity = max(0.0, min(1.0, overall_fidelity))

    return {
        "unrelated_diff_rate": round(unrelated_diff_rate, 4),
        "frozen_context_violation": frozen_violation,
        "action_scope_excess": round(action_scope_excess, 4),
        "overall_fidelity": round(overall_fidelity, 4),
        "low_fidelity": overall_fidelity < FIDELITY_THRESHOLD,
    }
