from __future__ import annotations

import re
from bagel.schemas.base import StrictBaseModel


class ErrorItem(StrictBaseModel):
    file: str
    line: int
    func: str | None = None
    message: str | None = None
    code_line: str | None = None


class ErrorTrace(StrictBaseModel):
    errors: list[ErrorItem] = []


class TracebackParser:
    """Dissects test execution output and standard tracebacks into structured formats."""

    def parse(self, output: str) -> ErrorTrace:
        errors = []
        # Pattern to match: File "parser.py", line 42, in parse_row
        file_line_pat = re.compile(r'File "([^"]+)", line (\d+)(?:, in (\w+))?')
        # Pattern to match E   IndexError: ... or similar pytest E lines
        err_msg_pat = re.compile(r'^E\s+([A-Za-z_]\w*Error|AssertionError|Exception):\s*(.*)$', re.MULTILINE)

        lines = output.splitlines()
        for idx, line in enumerate(lines):
            file_match = file_line_pat.search(line)
            if file_match:
                file_path = file_match.group(1)
                line_no = int(file_match.group(2))
                func_name = file_match.group(3)

                # Look ahead for a matching E-line or subsequent error lines
                msg = None
                code = None
                
                # Check next line for code snippet
                if idx + 1 < len(lines) and not lines[idx + 1].strip().startswith("E "):
                    code = lines[idx + 1].strip()

                for j in range(idx + 1, min(idx + 10, len(lines))):
                    e_match = err_msg_pat.search(lines[j])
                    if e_match:
                        msg = f"{e_match.group(1)}: {e_match.group(2)}"
                        break

                errors.append(
                    ErrorItem(
                        file=file_path,
                        line=line_no,
                        func=func_name,
                        message=msg,
                        code_line=code,
                    )
                )

        # Fallback to direct raw pattern match if no standard "File" traceback structure found
        if not errors:
            # Maybe standard simple pattern
            for match in re.finditer(r'([\w\-\./]+\.py):(\d+):(?:\s*(.*))?', output):
                msg = match.group(3).strip() if match.group(3) else "Syntax/Execution error"
                # Avoid capture groups containing subsequent file traces by truncating to newline
                if "\n" in msg:
                    msg = msg.split("\n")[0]
                errors.append(
                    ErrorItem(
                        file=match.group(1),
                        line=int(match.group(2)),
                        func=None,
                        message=msg,
                    )
                )

        return ErrorTrace(errors=errors)

    def format_for_model(self, trace: ErrorTrace, max_tokens: int = 500) -> str:
        if not trace.errors:
            return "No traceback or errors identified."

        formatted_lines = []
        for err in trace.errors:
            loc = f"File \"{err.file}\", line {err.line}"
            if err.func:
                loc += f", in {err.func}"
            formatted_lines.append(loc)
            if err.code_line:
                formatted_lines.append(f"    {err.code_line}")
            if err.message:
                formatted_lines.append(f"  {err.message}")
            formatted_lines.append("")

        output = "\n".join(formatted_lines)
        if len(output) > max_tokens * 4:
            output = output[:max_tokens * 4] + "\n[Traceback truncated due to size limitations]"
        return output
