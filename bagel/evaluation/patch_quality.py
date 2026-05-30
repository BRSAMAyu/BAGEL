from __future__ import annotations

import re
from dataclasses import dataclass

INTERNAL_ARTIFACT_PREFIXES = (
    ".sandbox_containment/",
    ".pytest_cache_isolated/",
    ".pycache_isolated/",
    ".pip_cache_isolated/",
    ".cache_isolated/",
)


@dataclass(frozen=True)
class PatchQuality:
    changed_files: list[str]
    changed_lines: int
    syntax_only: bool
    import_only: bool
    doc_or_comment_only: bool
    minimality_score: float
    forbidden_files: list[str]

    @property
    def no_forbidden_files(self) -> bool:
        return not self.forbidden_files


def analyze_patch_quality(
    patch: str,
    *,
    allowed_files: list[str] | None = None,
    max_lines_changed: int = 40,
) -> PatchQuality:
    """Classify patch quality without executing project code."""
    changed_files = extract_changed_files(patch)
    changed_lines_payload = _changed_payload_lines(patch)
    changed_lines = len(changed_lines_payload)
    semantic_lines = [line for line in changed_lines_payload if _is_semantic_line(line)]
    import_lines = [line for line in semantic_lines if _is_import_line(line)]
    doc_or_comment_lines = [line for line in changed_lines_payload if not _is_semantic_line(line)]
    syntax_only = not semantic_lines
    import_only = bool(semantic_lines) and len(import_lines) == len(semantic_lines)
    doc_or_comment_only = bool(changed_lines_payload) and len(doc_or_comment_lines) == len(changed_lines_payload)

    allowed = set(allowed_files or [])
    externally_relevant_files = [
        item for item in changed_files
        if not item.startswith(INTERNAL_ARTIFACT_PREFIXES)
    ]
    forbidden = sorted(set(externally_relevant_files) - allowed) if allowed else []
    if changed_lines == 0:
        minimality_score = 1.0
    else:
        minimality_score = max(0.0, min(1.0, max_lines_changed / max(changed_lines, max_lines_changed)))

    return PatchQuality(
        changed_files=changed_files,
        changed_lines=changed_lines,
        syntax_only=syntax_only or import_only or doc_or_comment_only,
        import_only=import_only,
        doc_or_comment_only=doc_or_comment_only,
        minimality_score=round(minimality_score, 4),
        forbidden_files=forbidden,
    )


def extract_changed_files(patch: str) -> list[str]:
    files: list[str] = []
    for match in re.finditer(r"^diff --git a/(.+?) b/(.+?)$", patch, re.MULTILINE):
        files.append(match.group(2))
    if files:
        return files
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            files.append(line.removeprefix("+++ b/").strip())
    return list(dict.fromkeys(files))


def _changed_payload_lines(patch: str) -> list[str]:
    lines: list[str] = []
    for line in patch.splitlines():
        if line.startswith(("+++", "---", "@@", "diff --git", "index ")):
            continue
        if line.startswith("+") or line.startswith("-"):
            content = line[1:].strip()
            if content:
                lines.append(content)
    return lines


def _is_semantic_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if stripped.startswith("#"):
        return False
    if stripped in {'"""', "'''"} or stripped.startswith(('"""', "'''")) or stripped.endswith(('"""', "'''")):
        return False
    if stripped.startswith(("from __future__ import", "import ", "from ")) and " import " in stripped:
        return True
    return True


def _is_import_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("import ") or (stripped.startswith("from ") and " import " in stripped)
