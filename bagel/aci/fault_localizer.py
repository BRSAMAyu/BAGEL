from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from bagel.aci.traceback_parser import ErrorTrace


class FaultLocalizer:
    """Combines tracebacks, AST symbol indexing, and file imports to localize bugs."""

    def localize(
        self,
        task_description: str,
        workspace: Path,
        error_trace: ErrorTrace | None = None,
    ) -> list[dict[str, Any]]:
        """Identify and rank likely candidate files where the bug resides.

        Returns a list of dicts: [{"file": str, "confidence": float, "reason": str}]
        """
        candidates: dict[str, dict[str, Any]] = {}

        # 1. Process traceback errors (highest confidence)
        if error_trace and error_trace.errors:
            for idx, err in enumerate(error_trace.errors):
                # Clean path
                filepath = err.file
                # If absolute, make relative
                if Path(filepath).is_absolute():
                    try:
                        filepath = str(Path(filepath).relative_to(workspace))
                    except ValueError:
                        pass
                
                # Exclude test files from being marked as bug roots if possible, but keep track
                is_test = "test" in filepath or "tests" in filepath
                confidence = 0.95 if not is_test else 0.40
                
                if filepath not in candidates:
                    candidates[filepath] = {
                        "file": filepath,
                        "confidence": confidence,
                        "reason": f"Mentioned in traceback frame at line {err.line}",
                    }
                else:
                    # Upgrade confidence
                    candidates[filepath]["confidence"] = max(candidates[filepath]["confidence"], confidence)

        # 2. Extract keywords from task description
        # Matches typical class, function, or file names like "broadcast", "parser.py", "apply_row"
        words = re.findall(r'\b[A-Za-z_][A-Za-z0-9_\.]*\b', task_description)
        exclusions = {
            # Python keywords
            "if", "in", "or", "is", "for", "def", "try", "and", "not", "as", "with", "from",
            "elif", "else", "except", "pass", "return", "class", "import", "while", "lambda",
            "assert", "break", "continue", "del", "finally", "global", "nonlocal", "raise",
            "yield", "async", "await",
            # Common short english stop words that are never programming symbols
            "to", "of", "on", "at", "by", "an", "the", "but", "are", "was", "were", "has", "had",
            "his", "her", "its", "our", "you", "she", "he", "we", "us", "my", "me", "so", "no",
            "go", "do"
        }
        keywords = {w for w in words if len(w) >= 2 and w not in exclusions and not w.isdigit()}

        # Check all python files in workspace for keyword matches
        try:
            for path in workspace.rglob("*.py"):
                if ".git" in path.parts or "__pycache__" in path.parts or ".venv" in path.parts:
                    continue
                rel_path = str(path.relative_to(workspace))
                
                # Score based on how many keywords match the filename or file content
                match_count = 0
                if any(kw in rel_path for kw in keywords):
                    match_count += 2
                
                try:
                    content = path.read_text(encoding="utf-8")
                    for kw in keywords:
                        if kw in content:
                            match_count += 1
                except Exception:
                    continue

                if match_count > 0:
                    confidence = min(0.85, 0.3 + 0.1 * match_count)
                    if rel_path in candidates:
                        candidates[rel_path]["confidence"] = max(candidates[rel_path]["confidence"], confidence)
                        candidates[rel_path]["reason"] += f" + matches {match_count} keywords"
                    else:
                        candidates[rel_path] = {
                            "file": rel_path,
                            "confidence": confidence,
                            "reason": f"Matches {match_count} symbols from issue description",
                        }
        except Exception:
            pass

        # Sort by confidence descending
        sorted_candidates = list(candidates.values())
        sorted_candidates.sort(key=lambda x: x["confidence"], reverse=True)

        return sorted_candidates
