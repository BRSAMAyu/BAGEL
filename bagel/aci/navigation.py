from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Any

from bagel.aci.tool_base import Tool, ToolResult, validate_path_in_workspace


class ViewFileTool(Tool):
    """SWE-agent style windowed file viewing tool."""

    name = "view"
    description = (
        "Open a file with a windowed view (default 100 lines). "
        "Arguments: 'path' (str, required), 'start_line' (int, optional, 1-based), 'end_line' (int, optional). "
        "Line numbers are always shown. Includes indicators for more content above/below."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        path_str = args.get("path")
        if not path_str:
            return ToolResult(False, "", error="Argument 'path' is required.")

        file_path = validate_path_in_workspace(workspace, path_str)
        if file_path is None:
            return ToolResult(False, "", error=f"Path escapes workspace: {path_str}")
        if not file_path.exists() or not file_path.is_file():
            return ToolResult(False, "", error=f"File not found: {path_str}")

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to read file: {e}")

        lines = content.splitlines()
        total_lines = len(lines)

        start_line = args.get("start_line", 1)
        if not isinstance(start_line, int) or start_line < 1:
            start_line = 1

        end_line = args.get("end_line")
        if end_line is None:
            end_line = start_line + 99
        else:
            if not isinstance(end_line, int) or end_line < start_line:
                end_line = start_line + 99

        start_idx = max(0, start_line - 1)
        end_idx = min(total_lines, end_line)

        output_lines = []
        if start_idx > 0:
            output_lines.append(f"[{start_idx} more lines above]")

        for idx in range(start_idx, end_idx):
            output_lines.append(f"{idx + 1}: {lines[idx]}")

        if end_idx < total_lines:
            output_lines.append(f"[{total_lines - end_idx} more lines below]")

        output_text = "\n".join(output_lines)
        return ToolResult(
            True,
            output_text,
            metadata={
                "path": path_str,
                "start_line": start_idx + 1,
                "end_line": end_idx,
                "total_lines": total_lines,
            },
        )


class SearchDirTool(Tool):
    """SWE-agent style search across directory returning only filenames and match counts."""

    name = "search_dir"
    description = (
        "Search for a text pattern in all files under the workspace directory. "
        "Arguments: 'pattern' (str, required). "
        "Returns filenames and match counts, NOT full lines. Max 100 files."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        pattern = args.get("pattern")
        if not pattern:
            return ToolResult(False, "", error="Argument 'pattern' is required.")

        results = []
        try:
            for path in sorted(workspace.rglob("*")):
                if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                    try:
                        content = path.read_text(encoding="utf-8")
                        count = content.count(pattern)
                        if count > 0:
                            rel_path = str(path.relative_to(workspace))
                            results.append((rel_path, count))
                    except Exception:
                        continue
        except Exception as e:
            return ToolResult(False, "", error=f"Directory search failed: {e}")

        results.sort(key=lambda x: x[1], reverse=True)

        if not results:
            return ToolResult(True, "No matches found.", metadata={"matches": []})

        max_files = 100
        truncated = len(results) > max_files
        display_results = results[:max_files]

        output_lines = []
        for file_path, count in display_results:
            output_lines.append(f"{file_path}: {count} matches")

        if truncated:
            output_lines.append(f"\n[Truncated: {len(results) - max_files} more files. Narrow your search pattern.]")

        return ToolResult(
            True,
            "\n".join(output_lines),
            metadata={"matches": [{"file": r[0], "count": r[1]} for r in results]},
        )


class SearchFileTool(Tool):
    """Search for a term within a single file returning line numbers and truncated matching lines."""

    name = "search_file"
    description = (
        "Search for a text pattern inside a specific file. "
        "Arguments: 'path' (str, required), 'pattern' (str, required). "
        "Returns matching line numbers and matching lines truncated to 200 chars."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        path_str = args.get("path")
        pattern = args.get("pattern")

        if not path_str or not pattern:
            return ToolResult(False, "", error="Arguments 'path' and 'pattern' are both required.")

        file_path = validate_path_in_workspace(workspace, path_str)
        if file_path is None:
            return ToolResult(False, "", error=f"Path escapes workspace: {path_str}")
        if not file_path.exists() or not file_path.is_file():
            return ToolResult(False, "", error=f"File not found: {path_str}")

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to read file: {e}")

        lines = content.splitlines()
        matches = []

        for idx, line in enumerate(lines):
            if pattern in line:
                trunc_line = line if len(line) <= 200 else line[:197] + "..."
                matches.append((idx + 1, trunc_line))

        if not matches:
            return ToolResult(True, "No matches found inside file.", metadata={"matches": []})

        output_lines = [f"{line_num}: {line_content}" for line_num, line_content in matches]
        return ToolResult(
            True,
            "\n".join(output_lines),
            metadata={"matches": [{"line": m[0], "content": m[1]} for m in matches]},
        )


class FindFileTool(Tool):
    """Find files by name pattern (glob)."""

    name = "find_file"
    description = (
        "Find files by glob pattern. "
        "Arguments: 'pattern' (str, required, e.g. '*.py' or '*test*'). "
        "Returns a list of relative paths matching the pattern."
    )

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        pattern = args.get("pattern")
        if not pattern:
            return ToolResult(False, "", error="Argument 'pattern' is required.")

        matched_files = []
        try:
            for path in sorted(workspace.rglob("*")):
                if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                    rel_path = str(path.relative_to(workspace))
                    if fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(rel_path, pattern):
                        matched_files.append(rel_path)
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to walk directory: {e}")

        if not matched_files:
            return ToolResult(True, "No matching files found.", metadata={"files": []})

        return ToolResult(
            True,
            "\n".join(matched_files),
            metadata={"files": matched_files},
        )
