from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path
from typing import Any

from bagel.schemas.audit import NecessityCandidate

class StaticAnalyzer:
    def materialize_action_fingerprint(self, workspace: Path, target_files: list[str], patch: str | None = None) -> str:
        anchors: list[str] = []
        for rel in target_files:
            path = workspace / rel
            if path.exists() and path.suffix == ".py":
                anchors.extend(self.python_symbol_anchors(path, patch=patch))
            elif path.exists():
                anchors.append(f"{rel}::{self.file_hash(path)[:12]}")
        if not anchors and patch:
            anchors = self.patch_anchors(patch)
        if not anchors:
            anchors = ["unknown_action_scope"]
        return " :: ".join(sorted(set(anchors)))

    def python_symbol_anchors(self, path: Path, patch: str | None = None) -> list[str]:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        modified_lines = self.modified_lines_from_patch(patch, path.name) if patch else set()
        anchors: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = getattr(node, "lineno", 0)
                end = getattr(node, "end_lineno", start)
                if not modified_lines or any(start <= line <= end for line in modified_lines):
                    anchors.append(f"{path.name}::{node.__class__.__name__}::{node.name}:{start}-{end}")
        if not anchors:
            anchors.append(f"{path.name}::module::{self.file_hash(path)[:12]}")
        return anchors

    def patch_anchors(self, patch: str) -> list[str]:
        files = re.findall(r"^\+\+\+ b/(.+)$", patch, flags=re.MULTILINE)
        symbols = re.findall(r"^@@.*@@\s*(.*)$", patch, flags=re.MULTILINE)
        joined = "::".join(files + [s.strip() for s in symbols if s.strip()])
        return [joined or f"patch::{hashlib.sha256(patch.encode()).hexdigest()[:12]}"]

    def modified_lines_from_patch(self, patch: str, filename: str) -> set[int]:
        lines: set[int] = set()
        current_file_matches = False
        new_line = 0
        for raw in patch.splitlines():
            if raw.startswith("+++ b/"):
                current_file_matches = raw.endswith(filename)
            elif raw.startswith("@@") and current_file_matches:
                match = re.search(r"\+(\d+)(?:,(\d+))?", raw)
                if match:
                    new_line = int(match.group(1))
            elif current_file_matches:
                if raw.startswith("+") and not raw.startswith("+++"):
                    lines.add(new_line)
                    new_line += 1
                elif raw.startswith("-") and not raw.startswith("---"):
                    continue
                else:
                    new_line += 1
        return lines

    def extract_necessity(self, workspace: Path, target_files: list[str], patch: str | None, max_new: int = 5) -> list[dict[str, Any]]:
        anchors: list[NecessityCandidate] = []
        patch_text = patch or ""
        modified_by_file = {rel: self.modified_lines_from_patch(patch_text, Path(rel).name) for rel in target_files}
        for rel in target_files:
            path = workspace / rel
            if not path.exists() or path.suffix != ".py":
                continue
            anchors.extend(self._extract_ast_necessity(path, modified_by_file.get(rel, set()), max_new - len(anchors)))
            if len(anchors) >= max_new:
                return [item.model_dump(mode="json") for item in anchors[:max_new]]
        patterns = [
            (r"len\(([^)]+)\)", "shape_invariant", "rank/length assumption"),
            (r"\.shape", "shape_invariant", "shape attribute assumption"),
            (r"\.dtype|astype|float|int", "dtype_invariant", "dtype assumption"),
            (r"import\s+(\w+)", "dependency_assumption", "dependency availability assumption"),
        ]
        for pattern, belief_type, description in patterns:
            for match in re.finditer(pattern, patch_text):
                anchors.append(
                    NecessityCandidate(
                        anchor_type="patch_line",
                        anchor_location=match.group(0),
                        inferred_assumption=f"{belief_type}: {description}",
                        evidence_snippet=match.group(0),
                        confidence="medium",
                        metadata={"source": "patch_ast_lexical", "belief_type": belief_type},
                    )
                )
                if len(anchors) >= max_new:
                    return [item.model_dump(mode="json") for item in anchors]
        return [item.model_dump(mode="json") for item in anchors]

    def extract_necessity_v2(
        self,
        patch_text: str,
        file_path: str,
        source_code: str,
        max_new: int = 5,
        max_distance: int = 2,
    ) -> list[NecessityCandidate]:
        """Extract necessary assumptions from a patch using AST analysis.

        Rules from eng doc Section 15.4:
        1. Compute geodesic distance in AST/call graph from modified lines
        2. Only keep candidates with D <= max_distance
        3. Single attribution cycle max *max_new* new omitted beliefs
        4. High-centrality global deps compressed to grouped axiom node
        5. Overflow goes to artifacts only, not active FIG
        """
        candidates: list[NecessityCandidate] = []

        # Parse the AST
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            # Fallback to regex-based extraction
            return self._fallback_regex_necessity(patch_text, file_path, max_new)

        # Find modified lines
        modified_lines = self._parse_patch_lines(patch_text)

        # Find AST nodes at modified lines
        modified_nodes = self._find_nodes_at_lines(tree, modified_lines)

        # Walk AST to find dependencies within max_distance
        for node in modified_nodes:
            for child in self._walk_with_depth(node, max_distance):
                if isinstance(child, ast.Compare):
                    candidate = self._extract_comparison_assumption(child, file_path)
                    if candidate is not None:
                        candidates.append(candidate)
                elif isinstance(child, ast.Subscript):
                    candidate = self._extract_index_assumption(child, file_path)
                    if candidate is not None:
                        candidates.append(candidate)
                elif isinstance(child, ast.Call):
                    candidate = self._extract_call_assumption(child, file_path)
                    if candidate is not None:
                        candidates.append(candidate)

        # Deduplicate by anchor_location (keep first occurrence)
        seen_locations: set[str] = set()
        unique_candidates: list[NecessityCandidate] = []
        for c in candidates:
            if c.anchor_location not in seen_locations:
                seen_locations.add(c.anchor_location)
                unique_candidates.append(c)
        candidates = unique_candidates

        # Hub compression: group high-centrality stdlib imports
        stdlib_candidates = [c for c in candidates if self._is_stdlib_import(c.anchor_location)]
        if len(stdlib_candidates) > 2:
            candidates = [c for c in candidates if not self._is_stdlib_import(c.anchor_location)]
            candidates.append(
                NecessityCandidate(
                    anchor_type="trace_assumption",
                    anchor_location=f"{file_path}:stdlib_grouped",
                    inferred_assumption="Standard library dependencies (grouped axiom)",
                    evidence_snippet=f"{len(stdlib_candidates)} stdlib dependencies compressed",
                    confidence="low",
                )
            )

        # Limit to max_new
        return candidates[:max_new]

    # ------------------------------------------------------------------
    # extract_necessity_v2 helpers
    # ------------------------------------------------------------------

    def _parse_patch_lines(self, patch_text: str) -> set[int]:
        """Parse unified diff and return the set of new-file line numbers."""
        lines: set[int] = set()
        new_line = 0
        in_hunk = False
        for raw in patch_text.splitlines():
            if raw.startswith("@@"):
                match = re.search(r"\+(\d+)(?:,(\d+))?", raw)
                if match:
                    new_line = int(match.group(1))
                    in_hunk = True
                else:
                    in_hunk = False
            elif in_hunk:
                if raw.startswith("+") and not raw.startswith("+++"):
                    lines.add(new_line)
                    new_line += 1
                elif raw.startswith("-") and not raw.startswith("---"):
                    continue
                else:
                    new_line += 1
        return lines

    def _find_nodes_at_lines(self, tree: ast.AST, lines: set[int]) -> list[ast.AST]:
        """Find the smallest AST nodes that span any of the given *lines*."""
        if not lines:
            return [tree]
        nodes: list[ast.AST] = []
        for node in ast.walk(tree):
            start = getattr(node, "lineno", None)
            end = getattr(node, "end_lineno", start)
            if start is not None and end is not None:
                if any(start <= line <= end for line in lines):
                    nodes.append(node)
        return nodes if nodes else [tree]

    def _walk_with_depth(self, node: ast.AST, max_depth: int) -> list[ast.AST]:
        """Walk the AST subtree collecting all nodes within *max_depth* levels."""
        collected: list[ast.AST] = []
        queue: list[tuple[ast.AST, int]] = [(node, 0)]
        while queue:
            current, depth = queue.pop(0)
            if depth > max_depth:
                continue
            collected.append(current)
            for child in ast.iter_child_nodes(current):
                queue.append((child, depth + 1))
        return collected

    def _extract_comparison_assumption(
        self, node: ast.Compare, file_path: str
    ) -> NecessityCandidate | None:
        """Extract an assumption from a comparison expression (rank/shape/dtype)."""
        lineno = getattr(node, "lineno", 0)
        # Determine what is being compared
        left_desc = self._expr_description(node.left)
        for op, comparator in zip(node.ops, node.comparators):
            comp_desc = self._expr_description(comparator)
            op_str = self._op_symbol(op)
            if left_desc:
                return NecessityCandidate(
                    anchor_type="ast_condition",
                    anchor_location=f"{file_path}:{lineno}:compare",
                    inferred_assumption=f"{left_desc} {op_str} {comp_desc} (comparison assumption)",
                    evidence_snippet=f"{left_desc} {op_str} {comp_desc}",
                    confidence="high",
                    metadata={"belief_type": "comparison_invariant", "source": "ast_distance<=2"},
                )
        return None

    def _extract_index_assumption(
        self, node: ast.Subscript, file_path: str
    ) -> NecessityCandidate | None:
        """Extract an assumption from a subscript/index expression."""
        lineno = getattr(node, "lineno", 0)
        value_desc = self._expr_description(node.value)
        slice_desc = self._expr_description(node.slice) if isinstance(node.slice, ast.AST) else str(node.slice)
        if value_desc:
            return NecessityCandidate(
                anchor_type="ast_condition",
                anchor_location=f"{file_path}:{lineno}:subscript",
                inferred_assumption=f"Index into {value_desc} with {slice_desc} is valid",
                evidence_snippet=f"{value_desc}[{slice_desc}]",
                confidence="medium",
                metadata={"belief_type": "index_invariant", "source": "ast_distance<=2"},
            )
        return None

    def _extract_call_assumption(
        self, node: ast.Call, file_path: str
    ) -> NecessityCandidate | None:
        """Extract an assumption from a function call (shape, dtype, len, etc.)."""
        lineno = getattr(node, "lineno", 0)
        call_name = self._call_name(node.func)
        # Only extract for known assumption-generating calls
        interesting = {"len", "shape", "dtype", "size", "astype", "reshape", "view"}
        if call_name.lower() not in interesting:
            return None
        return NecessityCandidate(
            anchor_type="ast_condition",
            anchor_location=f"{file_path}:{lineno}:{call_name}",
            inferred_assumption=f"{call_name}(...) return value assumption",
            evidence_snippet=f"{call_name}(...)",
            confidence="medium",
            metadata={"belief_type": "call_assumption", "source": "ast_distance<=2"},
        )

    def _fallback_regex_necessity(
        self, patch_text: str, file_path: str, max_new: int
    ) -> list[NecessityCandidate]:
        """Regex-based fallback when AST parsing fails."""
        candidates: list[NecessityCandidate] = []
        patterns = [
            (r"len\(([^)]+)\)", "shape_invariant", "rank/length assumption"),
            (r"\.shape", "shape_invariant", "shape attribute assumption"),
            (r"\.dtype|astype|float|int", "dtype_invariant", "dtype assumption"),
            (r"import\s+(\w+)", "dependency_assumption", "dependency availability assumption"),
        ]
        for pattern, belief_type, description in patterns:
            for match in re.finditer(pattern, patch_text):
                candidates.append(
                    NecessityCandidate(
                        anchor_type="patch_line",
                        anchor_location=match.group(0),
                        inferred_assumption=f"{belief_type}: {description}",
                        evidence_snippet=match.group(0),
                        confidence="medium",
                        metadata={"source": "patch_regex_fallback", "belief_type": belief_type},
                    )
                )
                if len(candidates) >= max_new:
                    return candidates
        return candidates

    @staticmethod
    def _is_stdlib_import(anchor_location: str) -> bool:
        """Check whether *anchor_location* refers to a stdlib import."""
        stdlib_prefixes = (
            "os", "sys", "json", "re", "math", "collections", "itertools",
            "functools", "pathlib", "typing", "dataclasses", "abc", "io",
            "hashlib", "subprocess", "shutil", "tempfile", "logging",
            "unittest", "copy", "operator", "textwrap", "string",
            "datetime", "time", "threading", "multiprocessing", "queue",
            "socket", "http", "urllib", "email", "html", "xml", "csv",
        )
        # anchor_location is like "file.py:lineno:module_name"
        parts = anchor_location.split(":")
        module_name = parts[-1] if parts else ""
        return module_name in stdlib_prefixes or any(
            module_name.startswith(p + ".") for p in stdlib_prefixes
        )

    def _expr_description(self, node: ast.AST) -> str:
        """Produce a short human-readable description of an AST expression."""
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            parent = self._expr_description(node.value)
            return f"{parent}.{node.attr}" if parent else node.attr
        if isinstance(node, ast.Constant):
            return repr(node.value)
        if isinstance(node, ast.Call):
            return f"{self._call_name(node.func)}(...)"
        if isinstance(node, ast.Subscript):
            value = self._expr_description(node.value)
            return f"{value}[...]"
        return type(node).__name__

    @staticmethod
    def _op_symbol(op: ast.AST) -> str:
        """Return a short symbol for a comparison operator."""
        _OP_MAP: dict[type[ast.AST], str] = {
            ast.Eq: "==",
            ast.NotEq: "!=",
            ast.Lt: "<",
            ast.LtE: "<=",
            ast.Gt: ">",
            ast.GtE: ">=",
            ast.Is: "is",
            ast.IsNot: "is not",
            ast.In: "in",
            ast.NotIn: "not in",
        }
        return _OP_MAP.get(type(op), type(op).__name__)

    def ast_summary(self, workspace: Path, target_files: list[str]) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        for rel in target_files:
            path = workspace / rel
            if path.exists() and path.suffix == ".py":
                tree = ast.parse(path.read_text(encoding="utf-8"))
                summary[rel] = {
                    "functions": [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))],
                    "classes": [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)],
                    "imports": [self._import_name(node) for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))],
                }
        return summary

    def dataflow_summary(self, workspace: Path, target_files: list[str]) -> dict[str, Any]:
        summary: dict[str, Any] = {}
        for rel in target_files:
            path = workspace / rel
            if path.exists() and path.suffix == ".py":
                tree = ast.parse(path.read_text(encoding="utf-8"))
                reads: set[str] = set()
                writes: set[str] = set()
                calls: set[str] = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Name):
                        if isinstance(node.ctx, ast.Store):
                            writes.add(node.id)
                        elif isinstance(node.ctx, ast.Load):
                            reads.add(node.id)
                    elif isinstance(node, ast.Call):
                        calls.add(self._call_name(node.func))
                summary[rel] = {"reads": sorted(reads), "writes": sorted(writes), "calls": sorted(calls)}
        return summary

    def check_valid_while(self, workspace: Path, conditions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for condition in conditions:
            kind = condition.get("kind")
            target = condition.get("target")
            expected = condition.get("expected_hash")
            if kind == "file_hash_unchanged" and target:
                path = workspace / str(target)
                actual = self.file_hash(path) if path.exists() else None
                results.append({**condition, "status": "valid" if actual == expected else "stale", "actual_hash": actual})
            else:
                results.append({**condition, "status": "report_only"})
        return results

    def file_hash(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _extract_ast_necessity(self, path: Path, modified_lines: set[int], limit: int) -> list[NecessityCandidate]:
        if limit <= 0:
            return []
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return []
        anchors: list[NecessityCandidate] = []
        for node in ast.walk(tree):
            lineno = getattr(node, "lineno", 0)
            if modified_lines and lineno and min(abs(lineno - line) for line in modified_lines) > 20:
                continue
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "len":
                anchors.append(NecessityCandidate(anchor_type="ast_condition", anchor_location=f"{path.name}:{lineno}:len", inferred_assumption="input rank/length is constrained", evidence_snippet="len(...)", confidence="high", metadata={"belief_type": "shape_invariant", "source": "ast_distance<=2"}))
            elif isinstance(node, ast.Attribute) and node.attr in {"shape", "dtype", "device"}:
                belief_type = "shape_invariant" if node.attr == "shape" else "dtype_invariant"
                anchors.append(NecessityCandidate(anchor_type="ast_condition", anchor_location=f"{path.name}:{lineno}:{node.attr}", inferred_assumption=f"{node.attr} contract assumption", evidence_snippet=node.attr, confidence="medium", metadata={"belief_type": belief_type, "source": "ast_distance<=2"}))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                anchors.append(NecessityCandidate(anchor_type="trace_assumption", anchor_location=f"{path.name}:{lineno}:{self._import_name(node)}", inferred_assumption="dependency availability assumption", evidence_snippet=self._import_name(node), confidence="medium", metadata={"belief_type": "dependency_assumption", "source": "ast_distance<=2"}))
            if len(anchors) >= limit:
                return anchors
        return anchors

    def _import_name(self, node: ast.Import | ast.ImportFrom) -> str:
        if isinstance(node, ast.Import):
            return ",".join(alias.name for alias in node.names)
        return node.module or ""

    def _call_name(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return type(node).__name__
