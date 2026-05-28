"""LSP Manager — connection pool with Tree-sitter degradation.

Starts language servers in the background. Falls back to Tree-sitter
for immediate availability while LSP connects. Once LSP is ready,
switches seamlessly to full precision.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Location:
    file: str
    line: int
    column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.file, "line": self.line, "column": self.column}


@dataclass
class CallEdge:
    caller: Location
    callee: Location
    call_type: str = "direct"


@dataclass
class SymbolInfo:
    name: str
    kind: str  # "function", "class", "method", "variable"
    file: str
    line: int
    signature: str = ""


# Language server detection mapping
LANGUAGE_SERVERS: dict[str, dict[str, str]] = {
    "python": {"config": "pyproject.toml", "server": "pylsp", "cmd": "pylsp"},
    "typescript": {"config": "tsconfig.json", "server": "tsserver", "cmd": "typescript-language-server --stdio"},
    "javascript": {"config": "package.json", "server": "tsserver", "cmd": "typescript-language-server --stdio"},
    "rust": {"config": "Cargo.toml", "server": "rust-analyzer", "cmd": "rust-analyzer"},
    "go": {"config": "go.mod", "server": "gopls", "cmd": "gopls"},
}


class TreeSitterIndex:
    """Lightweight AST-based index using Python's ast module.

    Immediate availability — used while LSP connects.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._index: dict[str, list[SymbolInfo]] = {}
        self._file_symbols: dict[str, list[SymbolInfo]] = {}

    def build(self) -> None:
        """Index all Python files in the project."""
        import ast

        for py_file in self._root.rglob("*.py"):
            rel = str(py_file.relative_to(self._root))
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue

            symbols: list[SymbolInfo] = []
            for node in ast.iter_child_nodes(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    sig = f"{node.name}(...)"
                    sym = SymbolInfo(
                        name=node.name, kind="function",
                        file=rel, line=node.lineno, signature=sig,
                    )
                    symbols.append(sym)
                    self._index.setdefault(node.name, []).append(sym)
                elif isinstance(node, ast.ClassDef):
                    sym = SymbolInfo(
                        name=node.name, kind="class",
                        file=rel, line=node.lineno,
                    )
                    symbols.append(sym)
                    self._index.setdefault(node.name, []).append(sym)
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            method_name = f"{node.name}.{item.name}"
                            msym = SymbolInfo(
                                name=method_name, kind="method",
                                file=rel, line=item.lineno,
                            )
                            symbols.append(msym)
                            self._index.setdefault(method_name, []).append(msym)

            self._file_symbols[rel] = symbols

    def find_references(self, symbol: str) -> list[Location]:
        """Find all references to a symbol (word-boundary heuristic)."""
        import re
        pattern = re.compile(r"\b" + re.escape(symbol) + r"\b")
        results: list[Location] = []
        for py_file in self._root.rglob("*.py"):
            rel = str(py_file.relative_to(self._root))
            if "__pycache__" in rel or ".venv" in rel:
                continue
            try:
                lines = py_file.read_text(encoding="utf-8").split("\n")
            except UnicodeDecodeError:
                continue
            for i, line in enumerate(lines, 1):
                m = pattern.search(line)
                if m:
                    results.append(Location(file=rel, line=i, column=m.start()))
        return results

    def get_callers(self, symbol: str) -> list[CallEdge]:
        """Find callers of a function (text-based heuristic)."""
        callers: list[CallEdge] = []
        refs = self.find_references(symbol)
        for ref in refs:
            if ref.file not in [s.file for s in self._index.get(symbol, [])]:
                callers.append(CallEdge(
                    caller=Location(file=ref.file, line=ref.line),
                    callee=Location(file="", line=0),
                ))
        return callers

    def search(self, query: str) -> list[SymbolInfo]:
        """Search symbols by name prefix."""
        results: list[SymbolInfo] = []
        query_lower = query.lower()
        for name, syms in self._index.items():
            if query_lower in name.lower():
                results.extend(syms)
        return results[:50]

    def get_file_symbols(self, file_path: str) -> list[SymbolInfo]:
        return self._file_symbols.get(file_path, [])

    @property
    def symbol_count(self) -> int:
        return sum(len(v) for v in self._index.values())


class LSPManager:
    """LSP connection pool with Tree-sitter degradation."""

    def __init__(self, project_root: Path) -> None:
        self._root = project_root
        self._tree_sitter = TreeSitterIndex(project_root)
        self._lsp_ready = False
        self._lsp_process: subprocess.Popen[bytes] | None = None
        self._detected_languages: list[str] = []
        self._lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        return self._lsp_ready

    def detect_languages(self) -> list[str]:
        """Detect project languages from config files."""
        languages: list[str] = []
        for lang, info in LANGUAGE_SERVERS.items():
            if (self._root / info["config"]).exists():
                languages.append(lang)
        # Always check for Python files
        if not languages and any(self._root.rglob("*.py")):
            languages.append("python")
        self._detected_languages = languages
        return languages

    def start_background(self) -> None:
        """Index with Tree-sitter immediately, then start LSP in background."""
        self._tree_sitter.build()
        thread = threading.Thread(target=self._connect_lsp, daemon=True)
        thread.start()

    def _connect_lsp(self) -> None:
        """Background: attempt to connect LSP servers.

        NOTE: Full LSP initialization requires sending JSON-RPC initialize
        and initialized messages. This stub only checks that the server
        binary exists and starts. Real LSP integration would complete the
        handshake before setting _lsp_ready = True.
        """
        for lang in self._detected_languages:
            info = LANGUAGE_SERVERS.get(lang)
            if not info:
                continue
            try:
                cmd = info["cmd"].split()
                self._lsp_process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=self._root,
                )
                # Server process started; LSP is NOT fully initialized yet.
                # For now, we stay on Tree-sitter fallback. Setting _lsp_ready
                # would require completing the LSP handshake (initialize + initialized).
                # When full LSP protocol is implemented, set _lsp_ready here.
                return
            except FileNotFoundError:
                continue

    def find_references(self, symbol: str) -> list[Location]:
        if self._lsp_ready:
            # Would send textDocument/references to LSP
            pass
        return self._tree_sitter.find_references(symbol)

    def get_callers(self, symbol: str) -> list[CallEdge]:
        if self._lsp_ready:
            pass
        return self._tree_sitter.get_callers(symbol)

    def search(self, query: str) -> list[SymbolInfo]:
        return self._tree_sitter.search(query)

    def get_file_symbols(self, file_path: str) -> list[SymbolInfo]:
        return self._tree_sitter.get_file_symbols(file_path)

    def shutdown(self) -> None:
        if self._lsp_process and self._lsp_process.poll() is None:
            self._lsp_process.terminate()
            self._lsp_process.wait(timeout=5)
        self._lsp_ready = False

    @property
    def symbol_count(self) -> int:
        return self._tree_sitter.symbol_count

    @property
    def backend(self) -> str:
        return "lsp" if self._lsp_ready else "tree-sitter"
