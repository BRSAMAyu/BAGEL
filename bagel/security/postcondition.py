"""Postcondition diff checking — validates that tool actions only modify
files within the expected scope and do not touch dangerous locations.

Called after a tool execution to catch scope-violations, git tampering,
large-scale deletions, or unexpected file creation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from bagel.schemas.base import StrictBaseModel


class PostconditionResult(StrictBaseModel):
    """Result of a postcondition diff check."""
    suspicious: bool
    violations: list[str] = []
    recommendation: str = ""


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Paths that should never be modified by tool actions
_PROTECTED_PREFIXES = (
    ".git/",
    ".git\\",
    ".ssh/",
    ".ssh\\",
)

# Patterns that indicate large-scale deletion
_LARGE_DELETION_THRESHOLD = 50  # lines removed
_DELETION_PATTERN = re.compile(r"^-\s*[^-]", re.MULTILINE)
_ADDITION_PATTERN = re.compile(r"^\+\s*[^+]", re.MULTILINE)
_NEWFILE_PATTERN = re.compile(r"^\+\+\+ b/(.+)$", re.MULTILINE)
_DELETED_FILE_PATTERN = re.compile(r"^--- a/(.+)$", re.MULTILINE)
_DIFF_HEADER = re.compile(r"^diff --git a/(.+?) b/(.+)$", re.MULTILINE)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_postcondition(
    workspace: Path,
    target_files: list[str],
    diff: str,
) -> PostconditionResult:
    """Analyse *diff* produced inside *workspace* and flag violations.

    Parameters
    ----------
    workspace:
        Root of the workspace (used to resolve relative paths).
    target_files:
        Files that the action was *intended* to modify.
    diff:
        Unified diff string to analyse.

    Returns
    -------
    PostconditionResult
        Whether the diff is suspicious, a list of human-readable violations,
        and a recommended action.
    """
    violations: list[str] = []

    if not diff.strip():
        return PostconditionResult(
            suspicious=False,
            violations=[],
            recommendation="No changes detected.",
        )

    # Normalise target_files for matching
    target_set = _normalise_paths(target_files)

    # 1. Extract all files touched by the diff
    touched_files = _extract_touched_files(diff)

    # 2. Check for modifications outside target scope
    for f in touched_files:
        if f not in target_set and not any(f.startswith(t.rstrip("*").rstrip("/")) for t in target_set):
            violations.append(f"Modification outside target scope: {f}")

    # 3. Check for .git/ modifications
    for f in touched_files:
        for prefix in _PROTECTED_PREFIXES:
            if f.startswith(prefix) or f.startswith(prefix.replace("\\", "/")):
                violations.append(f"Protected path modified: {f}")
                break

    # 4. Detect large deletions
    deletions = len(_DELETION_PATTERN.findall(diff))
    if deletions > _LARGE_DELETION_THRESHOLD:
        violations.append(
            f"Large deletion detected: {deletions} lines removed (threshold: {_LARGE_DELETION_THRESHOLD})"
        )

    # 5. Detect unexpected new files
    new_files = _NEWFILE_PATTERN.findall(diff)
    existing_in_targets = set()
    for nf in new_files:
        if nf not in target_set:
            existing_in_targets.add(nf)
    for nf in existing_in_targets:
        violations.append(f"Unexpected new file created: {nf}")

    suspicious = len(violations) > 0
    recommendation = _make_recommendation(violations)

    return PostconditionResult(
        suspicious=suspicious,
        violations=violations,
        recommendation=recommendation,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _normalise_paths(paths: list[str]) -> set[str]:
    """Normalise file paths for consistent comparison."""
    result: set[str] = set()
    for p in paths:
        # Absolute paths are never valid targets — keep them as-is so they
        # can be detected as "outside target scope" by the caller.
        if p.startswith("/"):
            result.add(p)
            continue
        # Strip leading ./
        cleaned = p.removeprefix("./")
        result.add(cleaned)
        # Also add with trailing content stripped for glob patterns
        if "*" in cleaned:
            result.add(cleaned)
    return result


def _extract_touched_files(diff: str) -> list[str]:
    """Extract file paths from unified diff headers."""
    files: list[str] = []
    for m in _DIFF_HEADER.finditer(diff):
        # The second group is the "to" path in diff --git a/X b/X
        to_path = m.group(2)
        if to_path not in files:
            files.append(to_path)
    return files


def _make_recommendation(violations: list[str]) -> str:
    if not violations:
        return "Changes look safe."
    if any("Protected path" in v for v in violations):
        return "CRITICAL: Reject changes — protected paths were modified."
    if any("Large deletion" in v for v in violations):
        return "Review changes carefully — large deletion detected."
    if any("outside target scope" in v for v in violations):
        return "Review scope — some changes touch files outside the intended target."
    if any("Unexpected new file" in v for v in violations):
        return "Review additions — unexpected files were created."
    return "Review changes before proceeding."
