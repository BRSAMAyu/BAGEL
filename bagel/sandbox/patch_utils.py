"""Robust patch extraction from LLM model output.

Handles the common cases where models return:
- Plain unified diff (ideal)
- JSON with a "patch" field containing text/explanation instead of diff
- Markdown-wrapped diffs (```diff ... ```)
- Natural language explanations with inline code blocks
- JSON objects with file edit instructions

The extractor tries multiple strategies in priority order and falls back to
str_replace-style extraction when unified diff generation fails.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ExtractedPatch:
    patch: str
    method: str  # "unified_diff" | "str_replace" | "empty"
    confidence: float  # 0.0 - 1.0


def extract_patch(raw_output: str) -> ExtractedPatch:
    """Extract a valid patch from raw model output.

    Tries strategies in priority order:
    1. Direct unified diff
    2. Markdown code block with diff
    3. JSON with "patch" field
    4. Inline diff fragments
    """
    if not raw_output or not raw_output.strip():
        return ExtractedPatch("", "empty", 0.0)

    # Strategy 1: Already a valid unified diff
    if _is_valid_diff(raw_output):
        cleaned = _deduplicate_diff(raw_output.strip())
        # If the text doesn't start with a diff header, extract just the diff portion
        if not cleaned.startswith("diff --git") and not cleaned.startswith("---"):
            loose = _extract_loose_diff(cleaned)
            if loose:
                cleaned = _deduplicate_diff(loose)
        return ExtractedPatch(cleaned, "unified_diff", 1.0)

    # Strategy 2: Markdown code block containing diff
    md_patch = _extract_from_markdown(raw_output)
    if md_patch and _is_valid_diff(md_patch):
        cleaned = _deduplicate_diff(md_patch)
        return ExtractedPatch(cleaned, "unified_diff", 0.9)

    # Strategy 3: JSON object with a "patch" field
    json_patch = _extract_from_json(raw_output)
    if json_patch:
        if _is_valid_diff(json_patch):
            cleaned = _deduplicate_diff(json_patch)
            return ExtractedPatch(cleaned, "unified_diff", 0.85)
        # The "patch" field might contain text that embeds a diff
        inner = _extract_from_markdown(json_patch)
        if inner and _is_valid_diff(inner):
            cleaned = _deduplicate_diff(inner)
            return ExtractedPatch(cleaned, "unified_diff", 0.8)

    # Strategy 4: Scan for diff fragments (loose matching)
    loose = _extract_loose_diff(raw_output)
    if loose and _is_valid_diff(loose):
        cleaned = _deduplicate_diff(loose)
        return ExtractedPatch(cleaned, "unified_diff", 0.6)

    # Strategy 5: Try to build str_replace edits from the output
    str_edit = _extract_str_replace(raw_output)
    if str_edit:
        return ExtractedPatch(str_edit, "str_replace", 0.5)

    return ExtractedPatch("", "empty", 0.0)


def normalize_patch_paths(diff_text: str, workspace: Path) -> str:
    """Normalize workspace-local absolute paths in unified diffs.

    Some providers emit patches with headers such as ``--- /abs/ws/foo.py``.
    That is a formatting error, not a semantic attempt to modify files outside
    the run workspace.  Convert only paths that resolve under *workspace* into
    canonical ``a/`` / ``b/`` diff paths.  Paths outside the workspace are left
    unchanged so the sandbox validator can reject them.
    """
    if not diff_text.strip():
        return diff_text

    try:
        ws = workspace.resolve()
    except OSError:
        return diff_text

    def normalize_path_token(token: str, side: str) -> str:
        if token == "/dev/null" or token.startswith(("a/", "b/")):
            return token
        path = Path(token)
        if not path.is_absolute():
            return token
        try:
            rel = path.resolve().relative_to(ws)
        except (OSError, ValueError):
            return token
        return f"{side}/{rel.as_posix()}"

    normalized: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith("--- ") or line.startswith("+++ "):
            prefix = line[:4]
            rest = line[4:]
            path_part, sep, suffix = rest.partition("\t")
            side = "a" if prefix == "--- " else "b"
            normalized.append(f"{prefix}{normalize_path_token(path_part, side)}{sep}{suffix}")
            continue

        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                left = normalize_path_token(parts[2], "a")
                right = normalize_path_token(parts[3], "b")
                normalized.append(" ".join([parts[0], parts[1], left, right, *parts[4:]]))
                continue

        normalized.append(line)

    trailing = "\n" if diff_text.endswith("\n") else ""
    return "\n".join(normalized) + trailing


# ---------------------------------------------------------------------------
# Strategy implementations
# ---------------------------------------------------------------------------

def _is_valid_diff(text: str) -> bool:
    """Check if text looks like a valid unified diff with real hunks."""
    text = text.strip()
    if not text:
        return False
    # Must have at least one diff header
    if "diff --git" not in text and not re.search(r"^---\s+a/", text, re.MULTILINE):
        return False
    # Must have at least one hunk header
    if not re.search(r"^@@\s", text, re.MULTILINE):
        return False
    # Must have at least one + or - line (not just headers)
    has_addition = bool(re.search(r"^\+(?!\+\+ )", text, re.MULTILINE))
    has_removal = bool(re.search(r"^-(?!-- )", text, re.MULTILINE))
    if not (has_addition or has_removal):
        return False
    # Reject pure sandbox-profile diffs (no real code files)
    lines = text.split("\n")
    non_sandbox = [l for l in lines if ".sandbox_profiles" not in l]
    if not non_sandbox:
        return False
    # Reject diffs that contain only test file changes.  Accept both git-style
    # diffs and plain unified diffs; many controlled benchmark fixtures use the
    # latter format ("--- a/file.py" / "+++ b/file.py").
    has_code_file = False
    for line in lines:
        if line.startswith("diff --git a/"):
            fp = line.split("diff --git a/")[-1].split()[0] if "diff --git a/" in line else ""
            if fp and not fp.startswith("tests/") and "/tests/" not in fp:
                has_code_file = True
                break
        if line.startswith(("--- a/", "+++ b/")):
            fp = line[6:].strip().split("\t", 1)[0]
            if fp and not fp.startswith("tests/") and "/tests/" not in fp:
                has_code_file = True
                break
    if not has_code_file:
        return False
    return True


def _extract_from_markdown(text: str) -> str | None:
    """Extract diff from markdown code blocks."""
    # ```diff ... ``` or ``` ... ```
    patterns = [
        r"```(?:diff|patch)\s*\n(.*?)```",
        r"```\s*\n(.*?)```",
    ]
    for pat in patterns:
        matches = re.findall(pat, text, re.DOTALL)
        for m in reversed(matches):  # Prefer last code block
            m = m.strip()
            if "diff --git" in m or re.search(r"^@@\s", m, re.MULTILINE):
                return m
    return None


def _extract_from_json(text: str) -> str | None:
    """Extract 'patch' field from a JSON object."""
    # Try direct JSON parse
    try:
        obj = json.loads(text.strip())
        if isinstance(obj, dict):
            for key in ("patch", "diff", "unified_diff", "code_diff"):
                val = obj.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    except (json.JSONDecodeError, ValueError):
        pass

    # Try to find JSON in text
    json_match = re.search(r"\{[^{}]*\"(?:patch|diff|unified_diff)\"[^{}]*\}", text, re.DOTALL)
    if json_match:
        try:
            obj = json.loads(json_match.group())
            for key in ("patch", "diff", "unified_diff", "code_diff"):
                val = obj.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        except (json.JSONDecodeError, ValueError):
            pass

    return None


def _extract_loose_diff(text: str) -> str | None:
    """Extract diff fragments from loosely formatted output.

    Finds diff headers and hunks even when wrapped in other text.
    """
    # Find all lines that look like diff content
    diff_lines: list[str] = []
    in_diff = False
    has_header = False
    has_hunk = False

    for line in text.split("\n"):
        stripped = line.rstrip()
        # Diff file header
        if stripped.startswith("diff --git "):
            in_diff = True
            has_header = True
            diff_lines.append(stripped)
        # --- a/ and +++ b/ lines
        elif in_diff and (stripped.startswith("--- ") or stripped.startswith("+++ ")):
            diff_lines.append(stripped)
        # Hunk header
        elif in_diff and re.match(r"^@@@\s", stripped):
            has_hunk = True
            diff_lines.append(stripped)
        elif in_diff and re.match(r"^@@\s", stripped):
            has_hunk = True
            diff_lines.append(stripped)
        # Content lines
        elif in_diff and (stripped.startswith("+") or stripped.startswith("-") or stripped.startswith(" ") or stripped == ""):
            diff_lines.append(stripped)
        else:
            # Non-diff line — might end the current diff block
            if in_diff and diff_lines:
                # End of this diff section
                in_diff = False

    if has_header and has_hunk:
        return "\n".join(diff_lines)
    return None


def _extract_str_replace(text: str) -> str | None:
    """Try to extract file edits as a str_replace-style description.

    Looks for patterns like:
    - "Replace X with Y in file Z"
    - Code blocks with old/new pairs
    """
    # Look for file paths mentioned with code changes
    file_pattern = re.findall(
        r"(?:file|path|in)\s*[:=]?\s*[`'\"]?([^\s`'\"]+\.(?:py|js|ts|go|rs|rb|java|c|cpp))\b",
        text, re.IGNORECASE
    )
    if not file_pattern:
        return None

    # Look for "replace X with Y" patterns
    replace_pattern = re.findall(
        r"replace\s+[`'\"](.+?)[`'\"]\s+with\s+[`'\"](.+?)[`'\"]",
        text, re.IGNORECASE | re.DOTALL
    )
    if replace_pattern:
        # Build a str_replace instruction JSON
        edits = []
        for old, new in replace_pattern:
            edits.append({"old_str": old, "new_str": new})
        if edits and file_pattern:
            result = {"__str_replace__": True, "file": file_pattern[0], "edits": edits}
            return json.dumps(result)

    return None


def apply_str_replace_edits(
    patch_json: str,
    workspace: Path,
) -> tuple[bool, str]:
    """Apply str_replace-style edits from extracted patch JSON.

    Returns (success, error_message_or_diff).
    """
    try:
        data = json.loads(patch_json)
    except json.JSONDecodeError:
        return False, "Invalid JSON"

    if not data.get("__str_replace__"):
        return False, "Not a str_replace payload"

    file_path = data.get("file", "")
    edits = data.get("edits", [])
    if not file_path or not edits:
        return False, "Missing file or edits"

    try:
        resolved_ws = workspace.resolve()
        target = (workspace / file_path).resolve()
        if resolved_ws not in target.parents and target != resolved_ws:
            return False, "Path traversal detected: target escapes workspace"
    except Exception as exc:
        return False, f"Invalid target path: {exc}"

    if not target.exists():
        return False, f"File not found: {file_path}"

    import difflib

    original = target.read_text(encoding="utf-8")
    content = original

    for edit in edits:
        old_str = edit.get("old_str", "")
        new_str = edit.get("new_str", "")
        if not old_str:
            continue
        count = content.count(old_str)
        if count == 0:
            return False, f"old_str not found in {file_path}"
        if count > 1:
            return False, f"old_str matched {count} times in {file_path}"
        content = content.replace(old_str, new_str, 1)

    if content == original:
        return False, "No changes applied"

    target.write_text(content, encoding="utf-8")

    # Return the diff for audit
    diff_lines = list(difflib.unified_diff(
        original.splitlines(),
        content.splitlines(),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
        lineterm="",
    ))
    return True, "\n".join(diff_lines)


def _filter_source_file_diffs(diff_text: str) -> str:
    """Filter diff to keep only source file changes (not test or sandbox files).

    For SWE-bench tasks, the model may generate test file diffs or sandbox profile
    diffs. We strip those out since:
    - Test files are provided by the test_patch and shouldn't be modified by model
    - Sandbox profile files are environment artifacts, not source code
    """
    if not diff_text.strip():
        return diff_text

    sections = split_diff_by_file(diff_text)
    filtered: list[str] = []

    for section in sections:
        match = re.match(r"diff --git a/(.+?) b/", section)
        if match:
            file_path = match.group(1)
            # Skip sandbox profile files
            if ".sandbox_profiles" in file_path:
                continue
            # Skip test files
            if file_path.startswith("tests/") or "/tests/" in file_path:
                continue
        filtered.append(section)

    return "\n".join(filtered)


def split_diff_by_file(diff_text: str) -> list[str]:
    """Split a multi-file diff into individual file diffs.

    Returns a list of diff strings, one per file.
    """
    if not diff_text.strip():
        return []

    sections: list[str] = []
    current_lines: list[str] = []

    for line in diff_text.split("\n"):
        if line.startswith("diff --git ") and current_lines:
            # Start of a new file section
            sections.append("\n".join(current_lines))
            current_lines = [line]
        else:
            current_lines.append(line)

    if current_lines:
        sections.append("\n".join(current_lines))

    return sections


def _deduplicate_diff(diff_text: str) -> str:
    """Remove duplicate file diffs and sandbox profile diffs.

    Models sometimes generate the same file edit multiple times, causing
    'patch corrupted' errors from git apply. Also removes .sandbox_profiles/
    diffs that come from model confusion about sandbox environment files.
    """
    sections = split_diff_by_file(diff_text)
    if not sections:
        return diff_text

    seen_files: set[str] = set()
    unique: list[str] = []

    for section in sections:
        # Extract file path from "diff --git a/path b/path"
        match = re.match(r"diff --git a/(.+?) b/", section)
        if match:
            file_path = match.group(1)
            # Skip sandbox profile files
            if ".sandbox_profiles" in file_path:
                continue
            # Skip test file patches — model shouldn't modify tests
            if file_path.startswith("tests/") or "/tests/" in file_path:
                continue
            if file_path in seen_files:
                continue  # Skip duplicate
            seen_files.add(file_path)
        unique.append(section)

    return "\n".join(unique)
