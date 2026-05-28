from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EditResult:
    changed: bool
    patch: str
    error: str | None = None


class StructuredEditEngine:
    """Small structured editor for benchmark adapters and deterministic tools."""

    def replace_text(self, root: Path, rel: str, old: str, new: str) -> EditResult:
        path = root / rel
        if not path.exists():
            return EditResult(False, "", f"missing file: {rel}")
        text = path.read_text(encoding="utf-8")
        if old not in text:
            return EditResult(False, "", "old text not found")
        updated = text.replace(old, new, 1)
        patch = self._diff(rel, text, updated)
        path.write_text(updated, encoding="utf-8")
        return EditResult(True, patch)

    def replace_line_range(self, root: Path, rel: str, start: int, end: int, replacement: list[str]) -> EditResult:
        path = root / rel
        if not path.exists():
            return EditResult(False, "", f"missing file: {rel}")
        lines = path.read_text(encoding="utf-8").splitlines()
        if start < 1 or end < start or end > len(lines):
            return EditResult(False, "", "invalid line range")
        updated_lines = lines[: start - 1] + replacement + lines[end:]
        original = "\n".join(lines) + "\n"
        updated = "\n".join(updated_lines) + "\n"
        patch = self._diff(rel, original, updated)
        path.write_text(updated, encoding="utf-8")
        return EditResult(True, patch)

    def validate_patch_paths(self, patch: str, allowed_files: list[str]) -> bool:
        allowed = set(allowed_files)
        touched = []
        for line in patch.splitlines():
            if line.startswith("+++ b/"):
                touched.append(line.removeprefix("+++ b/"))
        return bool(touched) and all(path in allowed for path in touched)

    def _diff(self, rel: str, original: str, updated: str) -> str:
        return "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
            )
        )
