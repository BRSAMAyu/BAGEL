from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SearchHit:
    file: str
    line: int
    text: str
    kind: str = "text"


class RepoSearch:
    """Local deterministic search tools shared by BAGEL profiles and baselines."""

    def grep(self, root: Path, pattern: str, *, limit: int = 50) -> list[SearchHit]:
        regex = re.compile(pattern)
        hits: list[SearchHit] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or self._ignored(path):
                continue
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for idx, line in enumerate(lines, start=1):
                if regex.search(line):
                    hits.append(SearchHit(str(path.relative_to(root)), idx, line.strip()))
                    if len(hits) >= limit:
                        return hits
        return hits

    def symbol_search(self, root: Path, symbol: str, *, limit: int = 50) -> list[SearchHit]:
        hits: list[SearchHit] = []
        for path in sorted(root.rglob("*.py")):
            if self._ignored(path):
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and symbol.lower() in node.name.lower():
                    hits.append(SearchHit(str(path.relative_to(root)), getattr(node, "lineno", 0), node.name, "symbol"))
                    if len(hits) >= limit:
                        return hits
        return hits

    def open_file(self, root: Path, rel: str, *, start: int = 1, end: int | None = None) -> str:
        path = root / rel
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        end = end or len(lines)
        return "\n".join(f"{idx}: {line}" for idx, line in enumerate(lines[start - 1:end], start=start))

    def _ignored(self, path: Path) -> bool:
        return any(part in {".git", "__pycache__", ".pytest_cache", ".venv", "runs", "node_modules"} for part in path.parts)
