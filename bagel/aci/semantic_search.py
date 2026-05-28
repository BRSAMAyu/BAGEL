"""Semantic Search — vector recall + graph diffusion.

Two-phase retrieval:
1. Vector similarity recalls candidates from the codebase
2. Graph expansion follows call/dependency edges for context

When no vector DB is available, falls back to text-based search.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class FileRelevance:
    path: str
    score: float
    reason: str = ""
    symbols: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "score": self.score, "reason": self.reason, "symbols": self.symbols}


class TextSearchBackend:
    """Fallback text-based search when no vector DB is available."""

    def search(self, query: str, root: Path, limit: int = 10) -> list[FileRelevance]:
        query_terms = set(re.findall(r"\w+", query.lower()))
        if not query_terms:
            return []

        scored: list[FileRelevance] = []
        for py_file in root.rglob("*.py"):
            rel = str(py_file.relative_to(root))
            if ".venv" in rel or "site-packages" in rel or "__pycache__" in rel:
                continue

            try:
                content = py_file.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue

            terms = set(re.findall(r"\w+", content.lower()))
            overlap = query_terms & terms
            if not overlap:
                continue

            score = len(overlap) / len(query_terms)
            # Boost if terms appear in file name
            name_terms = set(re.findall(r"\w+", Path(rel).stem.lower()))
            if overlap & name_terms:
                score *= 1.5

            scored.append(FileRelevance(
                path=rel,
                score=min(score, 1.0),
                reason=f"Matched: {', '.join(sorted(overlap))}",
            ))

        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:limit]


class SemanticSearcher:
    """Two-phase semantic search: vector recall + graph diffusion."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root
        self._backend = TextSearchBackend()
        self._call_graph: dict[str, list[str]] = {}

    def build_call_graph(self, lsp_manager: Any = None) -> None:
        """Build a lightweight call graph from LSP or AST."""
        if lsp_manager:
            for sym in lsp_manager.search(""):
                refs = lsp_manager.find_references(sym.name)
                self._call_graph[sym.file] = [
                    r.file for r in refs if r.file != sym.file
                ]

    def search(self, query: str, limit: int = 10) -> list[FileRelevance]:
        # Phase 1: Text search (vector recall when available)
        candidates = self._backend.search(query, self._root, limit=limit * 3)

        if not candidates:
            return []

        # Phase 2: Graph expansion (2 hops)
        expanded_paths: set[str] = set()
        for cand in candidates:
            expanded_paths.add(cand.path)
            neighbors = self._call_graph.get(cand.path, [])
            for neighbor in neighbors:
                expanded_paths.add(neighbor)
                second_hop = self._call_graph.get(neighbor, [])
                expanded_paths.update(second_hop)

        # Re-rank: boost files that appear in graph expansion
        path_to_candidate = {c.path: c for c in candidates}
        results: list[FileRelevance] = list(candidates)

        for path in expanded_paths:
            if path not in path_to_candidate:
                results.append(FileRelevance(
                    path=path,
                    score=0.3,
                    reason="Graph expansion (call dependency)",
                ))

        results.sort(key=lambda r: r.score, reverse=True)
        return results[:limit]
