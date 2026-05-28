from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from bagel.aci.tool_base import Tool, ToolResult


class ASTSignatureExtractor(ast.NodeVisitor):
    """AST visitor to extract classes, functions, and method signatures from a Python file."""

    def __init__(self) -> None:
        self.signatures: list[str] = []
        self.current_class: str | None = None

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.signatures.append(f"class {node.name}:")
        old_class = self.current_class
        self.current_class = node.name
        self.generic_visit(node)
        self.current_class = old_class

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Extract arguments
        args = []
        for arg in node.args.args:
            args.append(arg.arg)
        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")

        args_str = ", ".join(args)
        indent = "    " if self.current_class else ""
        self.signatures.append(f"{indent}def {node.name}({args_str}):")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        args = []
        for arg in node.args.args:
            args.append(arg.arg)
        if node.args.vararg:
            args.append(f"*{node.args.vararg.arg}")
        if node.args.kwarg:
            args.append(f"**{node.args.kwarg.arg}")

        args_str = ", ".join(args)
        indent = "    " if self.current_class else ""
        self.signatures.append(f"{indent}async def {node.name}({args_str}):")


class RepoMapTool(Tool):
    """Aider style token-budgeted repository map generator."""

    name = "repo_map"
    description = (
        "Generate a compact structure map of the repository showing files, "
        "classes, and method signatures without implementations."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        repo_map_lines = []
        try:
            for path in sorted(workspace.rglob("*.py")):
                if ".git" in path.parts or "__pycache__" in path.parts or ".venv" in path.parts:
                    continue

                rel_path = path.relative_to(workspace)
                try:
                    content = path.read_text(encoding="utf-8")
                    tree = ast.parse(content)
                    extractor = ASTSignatureExtractor()
                    extractor.visit(tree)

                    if extractor.signatures:
                        repo_map_lines.append(f"File: {rel_path}")
                        for sig in extractor.signatures:
                            repo_map_lines.append(f"  {sig}")
                        repo_map_lines.append("")
                except Exception:
                    # Skip unparseable Python files (e.g. syntax error files)
                    repo_map_lines.append(f"File: {rel_path} (Unparseable)")
                    repo_map_lines.append("")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to build repo map: {e}")

        output = "\n".join(repo_map_lines)
        
        # Crude token budget check: if exceeds ~3000 chars, truncate
        max_chars = 4000
        if len(output) > max_chars:
            output = output[:max_chars] + "\n\n[Truncated due to token budget bounds]"

        return ToolResult(True, output, metadata={"length": len(output)})


class GetDepsTool(Tool):
    """Extracts dependency graphs and import links for files or symbols."""

    name = "get_deps"
    description = (
        "Get dependency information for files. "
        "Arguments: 'path' (str, required). "
        "Returns the imports made by the file, and finds which other files import this file."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        path_str = args.get("path")
        if not path_str:
            return ToolResult(False, "", error="Argument 'path' is required.")

        target_file = workspace / path_str
        if not target_file.exists():
            return ToolResult(False, "", error=f"File not found: {path_str}")

        # 1. Parse targets imports
        imports = []
        try:
            content = target_file.read_text(encoding="utf-8")
            tree = ast.parse(content)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for name in node.names:
                        imports.append(name.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to parse target file imports: {e}")

        # 2. Find who imports this target file (imported_by)
        imported_by = []
        # Target module names to search for (e.g. if myapp/utils.py, look for myapp.utils, utils, utils.py)
        target_stem = target_file.stem
        target_rel = target_file.relative_to(workspace)
        module_parts = list(target_rel.with_suffix("").parts)
        module_full_path = ".".join(module_parts)

        try:
            for path in sorted(workspace.rglob("*.py")):
                if ".git" in path.parts or "__pycache__" in path.parts or ".venv" in path.parts:
                    continue
                if path == target_file:
                    continue

                try:
                    file_content = path.read_text(encoding="utf-8")
                    file_tree = ast.parse(file_content)
                    imports_in_file = False
                    for node in ast.walk(file_tree):
                        if isinstance(node, ast.Import):
                            for name in node.names:
                                if name.name == target_stem or name.name == module_full_path:
                                    imports_in_file = True
                        elif isinstance(node, ast.ImportFrom):
                            if node.module:
                                if node.module == target_stem or node.module == module_full_path or node.module.endswith("." + target_stem):
                                    imports_in_file = True

                    if imports_in_file:
                        imported_by.append(str(path.relative_to(workspace)))
                except Exception:
                    continue
        except Exception as e:
            return ToolResult(False, "", error=f"Dependency reverse check failed: {e}")

        output_lines = [
            f"Dependencies for: {path_str}",
            "Imports made by this file:",
        ]
        if imports:
            for imp in sorted(set(imports)):
                output_lines.append(f"  - {imp}")
        else:
            output_lines.append("  - (None)")

        output_lines.append("\nImported by other files in workspace:")
        if imported_by:
            for imp_by in sorted(set(imported_by)):
                output_lines.append(f"  - {imp_by}")
        else:
            output_lines.append("  - (None)")

        return ToolResult(
            True,
            "\n".join(output_lines),
            metadata={"imports": list(set(imports)), "imported_by": list(set(imported_by))},
        )
