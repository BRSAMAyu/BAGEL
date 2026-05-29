"""Git Discipline — automatic commit enforcement for Genesis phases.

Uses existing WorkspaceManager methods. Adds structured commit message
conventions per phase and slice completion.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bagel.repo.workspace import WorkspaceManager


class GitDiscipline:
    """Phase-level automatic git commit enforcement.

    All commits are made under the BAGEL Runtime identity:
      user.email = bagel@example.local
      user.name  = BAGEL Runtime

    Commit message convention:
      [genesis/{phase_id}] {phase_name}  — phase completion
      [genesis/value_slice] slice={id} completed — slice completion
      bagel checkpoint: {label}           — arbitrary checkpoint
    """

    def __init__(self, workspace: Path, runs_dir: Path | None = None) -> None:
        self._workspace = workspace
        self._runs_dir = runs_dir or (workspace.parent / "runs")

    def _wm(self) -> WorkspaceManager:
        from bagel.repo.workspace import WorkspaceManager
        return WorkspaceManager(self._runs_dir)

    def commit_on_phase_complete(
        self,
        phase_id: str,
        phase_name: str,
        workspace: Path,
        slice_id: str | None = None,
        extra: str = "",
    ) -> str:
        """Commit with structured message on phase completion."""
        msg = f"[genesis/{phase_id}] {phase_name}"
        if slice_id:
            msg += f" [slice:{slice_id}]"
        if extra:
            msg += f" — {extra}"
        return self._wm().commit_snapshot(workspace, msg)

    def commit_on_slice_complete(self, slice_id: str, workspace: Path, slice_name: str = "") -> str:
        """Commit with structured message on value slice completion."""
        name = f" — {slice_name}" if slice_name else ""
        return self._wm().commit_snapshot(workspace, f"[genesis/value_slice] {slice_id}{name} completed")

    def commit_on_checkpoint(self, label: str, workspace: Path) -> str:
        """Create an explicit checkpoint commit with a label."""
        return self._wm().commit_snapshot(workspace, f"bagel checkpoint: {label}")

    def commit_on_test_pass(self, test_name: str, workspace: Path) -> str:
        """Commit after a test suite passes."""
        return self._wm().commit_snapshot(workspace, f"bagel test: {test_name} PASSED")

    def create_shadow_worktree(self, task_id: str, commit_hash: str) -> Path:
        """Create an isolated shadow worktree for dangerous operations."""
        return self._wm().create_shadow_workspace(self._workspace, commit_hash, task_id)

    def merge_shadow(self, shadow_path: Path, workspace: Path, base_commit: str = "") -> tuple[bool, str]:
        """Merge a shadow worktree back using format-patch + am (no merge pollution)."""
        return self._wm().merge_shadow_branch(shadow_path, workspace, base_commit)

    def get_final_diff(self, workspace: Path, base_ref: str = "HEAD") -> str:
        """Get committed + uncommitted diff for the workspace."""
        return self._wm().final_diff(workspace, base_ref)

    def export_patch(self, workspace: Path, path: Path, base_ref: str = "HEAD") -> str:
        """Export workspace diff to a file."""
        return self._wm().export_patch(workspace, path, base_ref)