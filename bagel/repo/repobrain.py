"""RepoBrain — codebase intelligence for BAGEL.

Provides file, symbol, dependency, and test-impact indexes with:
- Incremental updates (only re-index changed files)
- Rich query API for task routing and impact analysis
- Audit mode for large-scale codebase review
"""
from __future__ import annotations

import ast
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.core.hashing import sha256_file


# ---------------------------------------------------------------------------
# Index data structures
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SymbolDef:
    name: str
    kind: str          # FunctionDef, AsyncFunctionDef, ClassDef
    file: str
    line: int
    end_line: int
    scope: str = ""    # Parent class or module


@dataclass(frozen=True)
class ImportEdge:
    source_file: str
    target_module: str
    imported_names: tuple[str, ...] = ()
    line: int = 0


@dataclass(frozen=True)
class CoverageLink:
    test_file: str
    test_name: str
    tested_files: tuple[str, ...]
    tested_symbols: tuple[str, ...]


@dataclass
class FileIndex:
    path: str
    language: str
    size_bytes: int
    sha256: str
    last_modified: float = 0.0
    symbols: list[SymbolDef] = field(default_factory=list)
    imports: list[ImportEdge] = field(default_factory=list)
    exported_symbols: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# RepoBrain Indexer
# ---------------------------------------------------------------------------

class RepoBrain:
    """Codebase intelligence engine with incremental indexing."""

    VERSION = 1

    def __init__(self, root: Path) -> None:
        self.root = root
        self.files: dict[str, FileIndex] = {}
        self._symbol_index: dict[str, list[SymbolDef]] = {}   # name -> [defs]
        self._dependency_graph: dict[str, set[str]] = {}       # file -> {imported_files}
        self._test_impacts: list[CoverageLink] = []
        self._index_version: int = 0
        self._last_full_index: float = 0.0

    # ------------------------------------------------------------------
    # Indexing
    # ------------------------------------------------------------------

    def build_full_index(self, *, max_file_bytes: int = 1_000_000) -> dict[str, Any]:
        """Build a complete index of the codebase."""
        started = time.time()
        count = 0
        self.files.clear()
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or self._ignored(path):
                continue
            rel = str(path.relative_to(self.root))
            lang = self._language(path)
            if lang == "unknown":
                continue

            size = path.stat().st_size
            if size > max_file_bytes:
                continue

            file_idx = self._index_file(path, rel, lang)
            self.files[rel] = file_idx
            count += 1

        self._rebuild_derived_indexes()
        self._last_full_index = time.time()
        self._index_version += 1

        return {
            "indexed_files": count,
            "total_symbols": sum(len(f.symbols) for f in self.files.values()),
            "total_imports": sum(len(f.imports) for f in self.files.values()),
            "elapsed_seconds": time.time() - started,
        }

    def incremental_update(self, changed_files: list[str] | None = None) -> dict[str, Any]:
        """Re-index only changed files (by sha256 diff or explicit list).

        If changed_files is None, detects changes by comparing sha256.
        """
        started = time.time()
        reindexed = 0

        if changed_files is None:
            # Detect changes by sha256
            for rel, file_idx in list(self.files.items()):
                path = self.root / rel
                if not path.exists():
                    del self.files[rel]
                    reindexed += 1
                    continue
                current_hash = sha256_file(path)
                if current_hash != file_idx.sha256:
                    lang = self._language(path)
                    self.files[rel] = self._index_file(path, rel, lang)
                    reindexed += 1
            # Check for new files
            for path in sorted(self.root.rglob("*")):
                if not path.is_file() or self._ignored(path):
                    continue
                rel = str(path.relative_to(self.root))
                if rel not in self.files:
                    lang = self._language(path)
                    if lang != "unknown":
                        self.files[rel] = self._index_file(path, rel, lang)
                        reindexed += 1
        else:
            for rel in changed_files:
                path = self.root / rel
                if not path.exists():
                    self.files.pop(rel, None)
                    reindexed += 1
                    continue
                lang = self._language(path)
                if lang != "unknown":
                    self.files[rel] = self._index_file(path, rel, lang)
                    reindexed += 1
                else:
                    self.files.pop(rel, None)
                    reindexed += 1

        self._rebuild_derived_indexes()
        self._index_version += 1

        return {
            "reindexed_files": reindexed,
            "elapsed_seconds": time.time() - started,
        }

    def _index_file(self, path: Path, rel: str, lang: str) -> FileIndex:
        sha = sha256_file(path)
        idx = FileIndex(
            path=rel,
            language=lang,
            size_bytes=path.stat().st_size,
            sha256=sha,
            last_modified=path.stat().st_mtime,
        )
        if lang == "python":
            idx.symbols, idx.imports, idx.exported_symbols = self._parse_python(path, rel)
        return idx

    def _parse_python(
        self, path: Path, rel: str,
    ) -> tuple[list[SymbolDef], list[ImportEdge], set[str]]:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (SyntaxError, UnicodeDecodeError):
            return [], [], set()

        symbols: list[SymbolDef] = []
        imports: list[ImportEdge] = []
        exported: set[str] = set()

        # __all__ detection
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "__all__":
                        if isinstance(node.value, ast.List):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    exported.add(elt.value)

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append(SymbolDef(
                    name=node.name, kind=type(node).__name__,
                    file=rel, line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                ))
                if not exported:
                    if not node.name.startswith("_"):
                        exported.add(node.name)
            elif isinstance(node, ast.ClassDef):
                symbols.append(SymbolDef(
                    name=node.name, kind="ClassDef",
                    file=rel, line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                ))
                if not exported and not node.name.startswith("_"):
                    exported.add(node.name)
                # Methods
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        symbols.append(SymbolDef(
                            name=child.name, kind=type(child).__name__,
                            file=rel, line=child.lineno,
                            end_line=getattr(child, "end_lineno", child.lineno),
                            scope=node.name,
                        ))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(ImportEdge(
                        source_file=rel,
                        target_module=alias.name,
                        imported_names=(alias.name,),
                        line=node.lineno,
                    ))
            elif isinstance(node, ast.ImportFrom):
                names = tuple(a.name for a in node.names) if node.names else ()
                if node.module:
                    imports.append(ImportEdge(
                        source_file=rel,
                        target_module=node.module,
                        imported_names=names,
                        line=node.lineno,
                    ))

        # If no __all__, export all non-private top-level names
        if not exported:
            for sym in symbols:
                if not sym.scope and not sym.name.startswith("_"):
                    exported.add(sym.name)

        return symbols, imports, exported

    def _rebuild_derived_indexes(self) -> None:
        """Rebuild symbol index, dependency graph, and test impacts."""
        # Symbol index
        self._symbol_index.clear()
        for file_idx in self.files.values():
            for sym in file_idx.symbols:
                self._symbol_index.setdefault(sym.name, []).append(sym)

        # Dependency graph
        self._dependency_graph.clear()
        for file_idx in self.files.values():
            deps: set[str] = set()
            for imp in file_idx.imports:
                resolved = self._resolve_import(imp.target_module, file_idx.path)
                if resolved:
                    deps.add(resolved)
            if deps:
                self._dependency_graph[file_idx.path] = deps

        # Test impacts
        self._test_impacts.clear()
        for file_idx in self.files.values():
            if self._is_test_file(file_idx.path):
                for sym in file_idx.symbols:
                    if sym.kind in ("FunctionDef", "AsyncFunctionDef") and sym.name.startswith("test_"):
                        tested = self._infer_test_targets(file_idx, sym)
                        self._test_impacts.append(CoverageLink(
                            test_file=file_idx.path,
                            test_name=sym.name,
                            tested_files=tuple(tested[0]),
                            tested_symbols=tuple(tested[1]),
                        ))

    def _resolve_import(self, module: str, from_file: str) -> str | None:
        """Resolve a module name to a file path in the index."""
        candidates = [
            module.replace(".", "/") + ".py",
            module.replace(".", "/") + "/__init__.py",
        ]
        for candidate in candidates:
            if candidate in self.files:
                return candidate
        return None

    # ------------------------------------------------------------------
    # Query API
    # ------------------------------------------------------------------

    def find_symbol(self, name: str) -> list[SymbolDef]:
        """Find all definitions of a symbol by name."""
        return self._symbol_index.get(name, [])

    def find_file(self, path_prefix: str) -> list[FileIndex]:
        """Find files whose path starts with the given prefix."""
        return [f for f in self.files.values() if f.path.startswith(path_prefix)]

    def dependents_of(self, file_path: str) -> list[str]:
        """Find all files that depend on (import from) the given file."""
        result = []
        for other, deps in self._dependency_graph.items():
            if file_path in deps:
                result.append(other)
        return result

    def dependencies_of(self, file_path: str) -> set[str]:
        """Find all files that the given file depends on."""
        return self._dependency_graph.get(file_path, set())

    def transitive_dependents(self, file_path: str, max_depth: int = 10) -> set[str]:
        """Find all transitively dependent files."""
        visited: set[str] = set()
        frontier = {file_path}
        for _ in range(max_depth):
            next_frontier: set[str] = set()
            for f in frontier:
                for dep in self.dependents_of(f):
                    if dep not in visited:
                        visited.add(dep)
                        next_frontier.add(dep)
            frontier = next_frontier
            if not frontier:
                break
        return visited

    def test_impact(self, changed_files: list[str]) -> list[CoverageLink]:
        """Find tests that should be re-run for the given changed files."""
        impacted: list[CoverageLink] = []
        changed_set = set(changed_files)
        for ti in self._test_impacts:
            if changed_set & set(ti.tested_files):
                impacted.append(ti)
        return impacted

    def file_stats(self) -> dict[str, Any]:
        """Return aggregate codebase statistics."""
        by_lang: dict[str, int] = {}
        total_symbols = 0
        total_lines = 0
        for f in self.files.values():
            by_lang[f.language] = by_lang.get(f.language, 0) + 1
            total_symbols += len(f.symbols)
            # Estimate lines from file size (rough: ~30 bytes per line)
            total_lines += f.size_bytes // 30

        return {
            "total_files": len(self.files),
            "total_symbols": total_symbols,
            "estimated_lines": total_lines,
            "by_language": by_lang,
            "test_impacts": len(self._test_impacts),
            "dependency_edges": sum(len(v) for v in self._dependency_graph.values()),
        }

    # ------------------------------------------------------------------
    # Audit Mode
    # ------------------------------------------------------------------

    def audit(self, *, max_file_bytes: int = 1_000_000) -> dict[str, Any]:
        """Run a comprehensive audit of the codebase.

        Returns potential issues:
        - Large files (>50KB)
        - Deep dependency chains
        - Untested modules
        - Duplicate symbol names
        """
        issues: list[dict[str, Any]] = []

        # Large files
        for f in self.files.values():
            if f.size_bytes > 50_000:
                issues.append({
                    "type": "large_file",
                    "severity": "info",
                    "file": f.path,
                    "size_kb": f.size_bytes // 1024,
                })

        # Deep dependency chains
        for file_path in self.files:
            chain = self._longest_dep_chain(file_path, max_depth=10)
            if len(chain) > 5:
                issues.append({
                    "type": "deep_dependency_chain",
                    "severity": "warn",
                    "file": file_path,
                    "chain_length": len(chain),
                    "chain": chain[:5],
                })

        # Untested modules (files with no test coverage)
        tested_files: set[str] = set()
        for ti in self._test_impacts:
            tested_files.update(ti.tested_files)
        for f in self.files.values():
            if f.language == "python" and f.path not in tested_files and not self._is_test_file(f.path):
                if f.symbols and not f.path.startswith(("setup.py", "conftest.py")):
                    issues.append({
                        "type": "untested_module",
                        "severity": "info",
                        "file": f.path,
                        "symbol_count": len(f.symbols),
                    })

        # Duplicate top-level symbols
        for name, defs in self._symbol_index.items():
            top_level = [d for d in defs if not d.scope]
            if len(top_level) > 1:
                issues.append({
                    "type": "duplicate_symbol",
                    "severity": "info",
                    "symbol": name,
                    "locations": [f"{d.file}:{d.line}" for d in top_level],
                })

        return {
            "total_issues": len(issues),
            "by_severity": {
                "warn": sum(1 for i in issues if i["severity"] == "warn"),
                "info": sum(1 for i in issues if i["severity"] == "info"),
            },
            "issues": issues,
        }

    def _longest_dep_chain(self, file_path: str, max_depth: int = 10) -> list[str]:
        """Find the longest dependency chain from a file."""
        visited: set[str] = set()
        chain: list[str] = []

        def dfs(current: str, depth: int) -> list[str]:
            if depth >= max_depth or current in visited:
                return []
            visited.add(current)
            best = [current]
            for dep in self._dependency_graph.get(current, set()):
                sub = dfs(dep, depth + 1)
                if len(sub) + 1 > len(best):
                    best = [current] + sub
            visited.discard(current)
            return best

        return dfs(file_path, 0)

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def save_index(self, path: Path) -> None:
        """Save the index to a JSON file for fast reload."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": self.VERSION,
            "root": str(self.root),
            "index_version": self._index_version,
            "last_full_index": self._last_full_index,
            "files": {
                rel: {
                    "path": f.path,
                    "language": f.language,
                    "size_bytes": f.size_bytes,
                    "sha256": f.sha256,
                    "last_modified": f.last_modified,
                    "symbols": [
                        {"name": s.name, "kind": s.kind, "file": s.file,
                         "line": s.line, "end_line": s.end_line, "scope": s.scope}
                        for s in f.symbols
                    ],
                    "imports": [
                        {"source_file": i.source_file, "target_module": i.target_module,
                         "imported_names": list(i.imported_names), "line": i.line}
                        for i in f.imports
                    ],
                    "exported_symbols": sorted(f.exported_symbols),
                }
                for rel, f in self.files.items()
            },
        }
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def load_index(self, path: Path) -> bool:
        """Load a previously saved index. Returns True if successful."""
        if not path.exists():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, KeyError):
            return False

        if data.get("version") != self.VERSION:
            return False

        self.files.clear()
        for rel, fdata in data.get("files", {}).items():
            idx = FileIndex(
                path=fdata["path"],
                language=fdata["language"],
                size_bytes=fdata["size_bytes"],
                sha256=fdata["sha256"],
                last_modified=fdata.get("last_modified", 0.0),
                symbols=[
                    SymbolDef(
                        name=s["name"], kind=s["kind"], file=s["file"],
                        line=s["line"], end_line=s["end_line"],
                        scope=s.get("scope", ""),
                    )
                    for s in fdata.get("symbols", [])
                ],
                imports=[
                    ImportEdge(
                        source_file=i["source_file"],
                        target_module=i["target_module"],
                        imported_names=tuple(i.get("imported_names", ())),
                        line=i.get("line", 0),
                    )
                    for i in fdata.get("imports", [])
                ],
                exported_symbols=set(fdata.get("exported_symbols", [])),
            )
            self.files[rel] = idx

        self._index_version = data.get("index_version", 0)
        self._last_full_index = data.get("last_full_index", 0.0)
        self._rebuild_derived_indexes()
        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_test_file(path: str) -> bool:
        name = Path(path).name
        return name.startswith("test_") or name.endswith("_test.py") or "conftest.py" in name

    def _infer_test_targets(self, file_idx: FileIndex, test_sym: SymbolDef) -> tuple[list[str], list[str]]:
        """Infer what files/symbols a test function targets."""
        tested_files: list[str] = []
        tested_symbols: list[str] = []

        for imp in file_idx.imports:
            resolved = self._resolve_import(imp.target_module, file_idx.path)
            if resolved and not self._is_test_file(resolved):
                tested_files.append(resolved)
                for name in imp.imported_names:
                    tested_symbols.append(name)

        # Also check test name patterns like test_foo_bar -> foo.py, bar()
        name_parts = test_sym.name.replace("test_", "").split("_")
        for part in name_parts:
            if len(part) >= 3:
                matches = self._symbol_index.get(part, [])
                for m in matches:
                    if not self._is_test_file(m.file):
                        tested_files.append(m.file)
                        tested_symbols.append(m.name)

        return (list(set(tested_files)), list(set(tested_symbols)))

    @staticmethod
    def _ignored(path: Path) -> bool:
        ignored_parts = {
            ".git", "__pycache__", ".pytest_cache", ".venv", "runs",
            "node_modules", "dist", "build", ".mypy_cache", ".ruff_cache",
            ".tox", ".eggs", ".nox", "htmlcov", ".coverage",
        }
        return any(part in ignored_parts for part in path.parts)

    @staticmethod
    def _language(path: Path) -> str:
        return {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".go": "go",
            ".rs": "rust",
            ".java": "java",
            ".cpp": "cpp",
            ".c": "c",
            ".h": "c",
        }.get(path.suffix, "unknown")
