"""Token Compressor — reduce context by sending only function signatures for non-target files.

Target files get full content. Everything else gets signatures only,
reducing context usage by 60-80% for large codebases.
"""
from __future__ import annotations

import ast
from pathlib import Path


def compress_file(content: str, is_target: bool = False) -> str:
    """Compress a Python file: full content for targets, signatures only for others."""
    if is_target:
        return content

    try:
        tree = ast.parse(content)
    except SyntaxError:
        # Non-parseable file: return first 20 lines as summary
        lines = content.split("\n")
        return "\n".join(lines[:20]) + ("\n... (truncated)" if len(lines) > 20 else "")

    parts: list[str] = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sig = _function_signature(node)
            parts.append(sig)
        elif isinstance(node, ast.ClassDef):
            parts.append(f"class {node.name}:")
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    parts.append(f"  {_function_signature(item)}")
        elif isinstance(node, ast.Import):
            parts.append(f"import {', '.join(a.name for a in node.names)}")
        elif isinstance(node, ast.ImportFrom):
            names = ", ".join(a.name for a in node.names)
            parts.append(f"from {node.module} import {names}")

    return "\n".join(parts) if parts else content[:500]


def _function_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Extract a function signature as a string."""
    args_parts = []
    for arg in node.args.args:
        arg_str = arg.arg
        if arg.annotation:
            arg_str += f": {ast.unparse(arg.annotation)}"
        args_parts.append(arg_str)

    returns = ""
    if node.returns:
        returns = f" -> {ast.unparse(node.returns)}"

    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    return f"{prefix}def {node.name}({', '.join(args_parts)}){returns}: ..."
