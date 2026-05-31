"""Tool Synthesizer — generate one-shot scripts for batch operations.

When an agent needs to perform 5+ identical operations (rename, reformat,
etc.), the synthesizer generates a Python script that handles them all in
one execution instead of invoking the atomic tool N times.
"""
from __future__ import annotations

import textwrap
import uuid
from dataclasses import dataclass
from typing import Any


@dataclass
class SynthesisRequest:
    intent: str
    target_count: int
    context: dict[str, Any]


@dataclass
class SynthesisResult:
    script: str
    script_id: str
    estimated_operations: int


BATCH_THRESHOLD = 5

TEMPLATES: dict[str, str] = {
    "rename": textwrap.dedent("""\
        import os, sys
        # Auto-generated batch rename script
        renames = RENAMES_DATA
        dry_run = DRY_RUN_DATA
        for old, new in renames.items():
            if dry_run:
                print("DRY RUN: " + old + " -> " + new)
            else:
                os.rename(old, new)
                print("Renamed: " + old + " -> " + new)
    """),
    "find_replace": textwrap.dedent("""\
        import re
        # Auto-generated batch find-replace script
        replacements = REPLACEMENTS_DATA
        files = FILES_DATA
        for path in files:
            try:
                with open(path, encoding='utf-8') as f:
                    content = f.read()
                for old, new in replacements.items():
                    content = content.replace(old, new)
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(content)
                print("Updated: " + path)
            except Exception as e:
                print("Error in " + path + ": " + str(e))
    """),
}


class ToolSynthesizer:
    """Generate one-shot batch scripts for repeated operations."""

    def should_synthesize(self, intent: str, target_count: int) -> bool:
        return target_count >= BATCH_THRESHOLD

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        template_key = self._match_template(request.intent)
        template = TEMPLATES.get(template_key, self._generic_template())

        context = request.context
        if template_key == "rename":
            script = template.replace("RENAMES_DATA", repr(context.get("renames", {})))
            script = script.replace("DRY_RUN_DATA", repr(context.get("dry_run", True)))
        elif template_key == "find_replace":
            script = template.replace("REPLACEMENTS_DATA", repr(context.get("replacements", {})))
            script = script.replace("FILES_DATA", repr(context.get("files", [])))
        else:
            script = self._generic_template().replace("INTENT_DATA", request.intent)

        return SynthesisResult(
            script=script,
            script_id=uuid.uuid4().hex[:8],
            estimated_operations=request.target_count,
        )

    def _match_template(self, intent: str) -> str:
        intent_lower = intent.lower()
        if "rename" in intent_lower:
            return "rename"
        if "replace" in intent_lower or "find" in intent_lower:
            return "find_replace"
        return "generic"

    @staticmethod
    def _generic_template() -> str:
        return textwrap.dedent("""\
            # Auto-generated script for: INTENT_DATA
            import sys
            print("Script generated for batch operation")
        """)
