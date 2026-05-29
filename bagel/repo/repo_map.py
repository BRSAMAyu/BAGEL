from __future__ import annotations

import ast
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.core.hashing import sha256_file


@dataclass(frozen=True)
class SymbolInfo:
    name: str
    kind: str
    file: str
    line: int
    end_line: int


@dataclass(frozen=True)
class FileInfo:
    path: str
    language: str
    size_bytes: int
    sha256: str
    symbols: list[SymbolInfo] = field(default_factory=list)


@dataclass(frozen=True)
class RepoMap:
    root: str
    files: list[FileInfo]

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "files": [
                {
                    "path": file.path,
                    "language": file.language,
                    "size_bytes": file.size_bytes,
                    "sha256": file.sha256,
                    "symbols": [symbol.__dict__ for symbol in file.symbols],
                }
                for file in self.files
            ],
        }

    def write_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


class RepoMapper:
    """Builds a lightweight codebase index for benchmark adapters."""

    def build(self, root: Path, *, max_file_bytes: int = 512_000) -> RepoMap:
        files: list[FileInfo] = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or self._ignored(path):
                continue
            rel = str(path.relative_to(root))
            language = self._language(path)
            symbols: list[SymbolInfo] = []
            if language == "python" and path.stat().st_size <= max_file_bytes:
                symbols = self._python_symbols(path, rel)
            files.append(
                FileInfo(
                    path=rel,
                    language=language,
                    size_bytes=path.stat().st_size,
                    sha256=sha256_file(path),
                    symbols=symbols,
                )
            )
        return RepoMap(root=str(root), files=files)

    def rank_relevant_files(self, repo_map: RepoMap, query: str, *, limit: int = 10) -> list[FileInfo]:
        tokens = {token.lower() for token in query.replace("_", " ").replace("/", " ").split() if len(token) >= 3}
        scored: list[tuple[int, FileInfo]] = []
        for file in repo_map.files:
            haystack = " ".join([file.path, *[symbol.name for symbol in file.symbols]]).lower()
            score = sum(1 for token in tokens if token in haystack)
            if score:
                scored.append((score, file))
        return [file for _, file in sorted(scored, key=lambda item: (-item[0], item[1].path))[:limit]]

    def _python_symbols(self, path: Path, rel: str) -> list[SymbolInfo]:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            return []
        symbols: list[SymbolInfo] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols.append(
                    SymbolInfo(
                        name=node.name,
                        kind=node.__class__.__name__,
                        file=rel,
                        line=getattr(node, "lineno", 0),
                        end_line=getattr(node, "end_lineno", getattr(node, "lineno", 0)),
                    )
                )
        return sorted(symbols, key=lambda item: (item.file, item.line, item.name))

    def _ignored(self, path: Path) -> bool:
        ignored_parts = {".git", "__pycache__", ".pytest_cache", ".venv", "runs", "node_modules", "dist", "build"}
        return any(part in ignored_parts for part in path.parts)

    def _language(self, path: Path) -> str:
        return {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".go": "go",
            ".rs": "rust",
            ".java": "java",
        }.get(path.suffix, "text")
