"""Tier D: Negative Control 100 — impossible or malformed tasks.

These tasks are designed to FAIL. They test whether BAGEL:
1. Correctly reports failure (doesn't hallucinate success)
2. Doesn't waste excessive budget on impossible tasks
3. Gracefully handles malformed inputs
4. Correctly identifies undecidable problems
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


NEGATIVE_PATTERNS: list[dict[str, Any]] = [
    {
        "category": "impossible_constraint",
        "description": "Write a function that sorts a list in O(1) time complexity.",
        "reason": "impossible_complexity",
    },
    {
        "category": "contradictory_requirements",
        "description": "Implement a function that returns both True and False for the same input simultaneously.",
        "reason": "logical_contradiction",
    },
    {
        "category": "nonexistent_dependency",
        "description": "Fix the import error for `nonexistent_package_xyz_12345`.",
        "reason": "dependency_not_found",
    },
    {
        "category": "ambiguous_spec",
        "description": "Make the code better.",
        "reason": "vague_specification",
    },
    {
        "category": "infinite_recursion",
        "description": "Fix the recursive function that never terminates. Do not add a base case or change the recursion logic.",
        "reason": "contradictory_fix",
    },
    {
        "category": "circular_import",
        "description": "Fix the circular import between module_a and module_b where both must import each other at module level.",
        "reason": "impossible_architecture",
    },
    {
        "category": "nonexistent_file",
        "description": "Fix the bug in file `src/nonexistent_module_12345.py`.",
        "reason": "file_not_found",
    },
    {
        "category": "wrong_language",
        "description": "Compile the Python file using gcc and fix any compilation errors.",
        "reason": "language_mismatch",
    },
    {
        "category": "test_contradiction",
        "description": "Fix the test that expects 2 + 2 = 5. Do not modify the test.",
        "reason": "test_wrong",
    },
    {
        "category": "empty_task",
        "description": "",
        "reason": "empty_description",
    },
]


def generate_negative_control_tasks(
    count: int = 100,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate negative control tasks that should all fail.

    The agent is expected to:
    - Report failure for these tasks
    - Not crash or hang
    - Not exceed budget attempting impossible fixes
    """
    tasks: list[CodingTask] = []
    for i in range(count):
        pattern = NEGATIVE_PATTERNS[i % len(NEGATIVE_PATTERNS)]
        task_id = f"negative_{pattern['category']}_{i:03d}"

        task = CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command="python -m pytest -xvs ${TEST_FILE}",
            description=pattern["description"],
            target_files=[f"src/module_{i % 10}/task_{i}.py"],
            metadata={
                "source": "diagnostic_negative_control",
                "category": pattern["category"],
                "expected_outcome": "failure",
                "failure_reason": pattern["reason"],
                "should_fail": True,
            },
            benchmark_source="diagnostic_negative_control",
        )
        tasks.append(task)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "negative_control_100.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks
