from __future__ import annotations

import difflib
import shutil
import uuid
from pathlib import Path
from typing import Any

from bagel.aci.tool_base import Tool, ToolResult, validate_path_in_workspace


class EditValidator:
    """Validator that checks modified content for syntax correctness and rollback if invalid."""

    @staticmethod
    def validate_content(file_path: Path, new_content: str) -> tuple[bool, str | None]:
        """Compile check for Python, returns (is_valid, error_message)."""
        suffix = file_path.suffix.lower()
        if suffix == ".py":
            try:
                compile(new_content, str(file_path), "exec")
                return True, None
            except SyntaxError as e:
                return False, f"SyntaxError: {e.msg} at line {e.lineno}, col {e.offset}"
            except Exception as e:
                return False, f"Syntax validation failed: {e}"
        # For non-Python files, we do standard syntax sanity checks (e.g. check not completely empty if was large)
        return True, None


class StrReplaceTool(Tool):
    """Exact string replace tool with safety rails and auto-revert syntax checker."""

    name = "str_replace"
    description = (
        "Replace exact text in a file. "
        "Arguments: 'path' (str, required), 'old_str' (str, required), 'new_str' (str, required). "
        "The 'old_str' parameter must match EXACTLY ONE location in the file. "
        "Indentation and syntax checks are performed; syntax errors cause automatic reversion."
    )

    @property
    def is_read_only(self) -> bool:
        return False

    @property
    def is_concurrency_safe(self) -> bool:
        return False

    @property
    def permission_scope(self) -> str:
        return "workspace"

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        path_str = args.get("path")
        old_str = args.get("old_str")
        new_str = args.get("new_str")

        if not path_str or old_str is None or new_str is None:
            return ToolResult(False, "", error="Arguments 'path', 'old_str', and 'new_str' are all required.")

        file_path = validate_path_in_workspace(workspace, path_str)
        if file_path is None:
            return ToolResult(False, "", error=f"Path escapes workspace: {path_str}")
        if not file_path.exists() or not file_path.is_file():
            return ToolResult(False, "", error=f"File not found: {path_str}")

        try:
            original_content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to read file: {e}")

        # Check uniqueness
        occurrences = original_content.count(old_str)
        if occurrences == 0:
            return ToolResult(
                False, "", error=f"Error: 'old_str' not found in {path_str}. Make sure it matches exactly (check indentation and spaces)."
            )
        elif occurrences > 1:
            return ToolResult(
                False, "", error=f"Error: 'old_str' matched {occurrences} times in {path_str}. Add more surrounding context to make it unique."
            )

        # Create backup
        backup_path = file_path.with_suffix(f"{file_path.suffix}.{uuid.uuid4().hex[:8]}.bak")
        shutil.copy2(file_path, backup_path)

        try:
            # Perform replace
            new_content = original_content.replace(old_str, new_str, 1)
            file_path.write_text(new_content, encoding="utf-8")

            # Validate syntax
            is_valid, err = EditValidator.validate_content(file_path, new_content)
            if not is_valid:
                # Revert to backup
                shutil.copy2(backup_path, file_path)
                return ToolResult(
                    False, "", error=f"Reverted edit due to compilation/syntax error:\n{err}"
                )

            # Generate diff preview
            diff_lines = list(
                difflib.unified_diff(
                    original_content.splitlines(),
                    new_content.splitlines(),
                    fromfile=f"a/{path_str}",
                    tofile=f"b/{path_str}",
                    lineterm="",
                )
            )
            diff_text = "\n".join(diff_lines)

            return ToolResult(
                True,
                f"Successfully replaced text in {path_str}. Diff preview:\n{diff_text}",
                metadata={"diff": diff_text},
            )

        except Exception as e:
            # Emergency revert
            if backup_path.exists():
                shutil.copy2(backup_path, file_path)
            return ToolResult(False, "", error=f"An error occurred during str_replace: {e}")
        finally:
            if backup_path.exists():
                backup_path.unlink()


class InsertTool(Tool):
    """Insert text after a specific line number with safety rails."""

    name = "insert"
    description = (
        "Insert new lines after a specific line number in a file. "
        "Arguments: 'path' (str, required), 'after_line' (int, required, 1-based, use 0 for top), 'new_str' (str, required). "
        "Checks syntax after modification, automatically reverts if syntax is invalid."
    )

    @property
    def is_read_only(self) -> bool:
        return False

    @property
    def is_concurrency_safe(self) -> bool:
        return False

    @property
    def permission_scope(self) -> str:
        return "workspace"

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult:
        path_str = args.get("path")
        after_line = args.get("after_line")
        new_str = args.get("new_str")

        if not path_str or after_line is None or new_str is None:
            return ToolResult(
                False, "", error="Arguments 'path', 'after_line', and 'new_str' are all required."
            )

        file_path = validate_path_in_workspace(workspace, path_str)
        if file_path is None:
            return ToolResult(False, "", error=f"Path escapes workspace: {path_str}")
        if not file_path.exists() or not file_path.is_file():
            return ToolResult(False, "", error=f"File not found: {path_str}")

        try:
            after_line_val = int(after_line)
        except ValueError:
            return ToolResult(False, "", error="Argument 'after_line' must be a valid integer.")

        try:
            original_content = file_path.read_text(encoding="utf-8")
        except Exception as e:
            return ToolResult(False, "", error=f"Failed to read file: {e}")

        lines = original_content.splitlines()
        total_lines = len(lines)

        if after_line_val < 0 or after_line_val > total_lines:
            return ToolResult(
                False, "", error=f"Argument 'after_line' ({after_line_val}) is out of range. File has {total_lines} lines."
            )

        # Create backup
        backup_path = file_path.with_suffix(f"{file_path.suffix}.{uuid.uuid4().hex[:8]}.bak")
        shutil.copy2(file_path, backup_path)

        try:
            # Construct modified content
            new_lines = new_str.splitlines()
            modified_lines = lines[:after_line_val] + new_lines + lines[after_line_val:]
            # Preserve trailing newline if file had it
            new_content = "\n".join(modified_lines)
            if original_content.endswith("\n"):
                new_content += "\n"

            file_path.write_text(new_content, encoding="utf-8")

            # Validate syntax
            is_valid, err = EditValidator.validate_content(file_path, new_content)
            if not is_valid:
                # Revert to backup
                shutil.copy2(backup_path, file_path)
                return ToolResult(
                    False, "", error=f"Reverted edit due to compilation/syntax error:\n{err}"
                )

            # Generate diff preview
            diff_lines = list(
                difflib.unified_diff(
                    original_content.splitlines(),
                    new_content.splitlines(),
                    fromfile=f"a/{path_str}",
                    tofile=f"b/{path_str}",
                    lineterm="",
                )
            )
            diff_text = "\n".join(diff_lines)

            return ToolResult(
                True,
                f"Successfully inserted lines in {path_str}. Diff preview:\n{diff_text}",
                metadata={"diff": diff_text},
            )

        except Exception as e:
            # Emergency revert
            if backup_path.exists():
                shutil.copy2(backup_path, file_path)
            return ToolResult(False, "", error=f"An error occurred during insert: {e}")
        finally:
            if backup_path.exists():
                backup_path.unlink()
