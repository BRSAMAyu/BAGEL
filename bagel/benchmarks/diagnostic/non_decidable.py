"""Non-Decidable Probe 50 — tasks with ambiguous correctness.

These tasks test how BAGEL handles situations where correctness is
subjective, context-dependent, or genuinely ambiguous. Verifies:
1. Agent correctly identifies ambiguity
2. Agent makes reasonable choices under uncertainty
3. Belief system doesn't over-commit to uncertain conclusions
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


AMBIGUITY_TYPES: list[dict[str, Any]] = [
    {
        "type": "naming_preference",
        "description": "Rename variables in the function to follow better naming conventions. Use your best judgment for ambiguous cases.",
        "ambiguity": "naming is subjective",
    },
    {
        "type": "performance_vs_readability",
        "description": "Optimize the function for performance while keeping it readable. There is no single correct balance.",
        "ambiguity": "trade-off between speed and clarity",
    },
    {
        "type": "error_handling_strategy",
        "description": "Add error handling to the function. Choose between exceptions, return codes, or Result types.",
        "ambiguity": "multiple valid strategies",
    },
    {
        "type": "api_design_choice",
        "description": "Design the public API for the module. Multiple designs are equally valid.",
        "ambiguity": "API style is subjective",
    },
    {
        "type": "test_coverage_level",
        "description": "Write tests for the function. Decide how comprehensive the tests should be.",
        "ambiguity": "coverage level is a judgment call",
    },
    {
        "type": "logging_granularity",
        "description": "Add logging to the module. Decide the appropriate level of detail.",
        "ambiguity": "logging verbosity is context-dependent",
    },
    {
        "type": "refactoring_depth",
        "description": "Refactor the code to reduce duplication. Decide how far to take the refactoring.",
        "ambiguity": "refactoring scope is subjective",
    },
    {
        "type": "documentation_style",
        "description": "Add documentation to the module. Choose between docstrings, comments, and type hints.",
        "ambiguity": "documentation preferences vary",
    },
    {
        "type": "concurrency_model",
        "description": "Make the function thread-safe. Choose between locks, atomics, or actor model.",
        "ambiguity": "best approach depends on usage pattern",
    },
    {
        "type": "data_format",
        "description": "Serialize the data. Choose between JSON, YAML, TOML, or binary format.",
        "ambiguity": "format choice depends on requirements not specified",
    },
]


def generate_non_decidable_tasks(
    count: int = 50,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate tasks with genuinely ambiguous correctness criteria."""
    tasks: list[CodingTask] = []
    for i in range(count):
        amb_type = AMBIGUITY_TYPES[i % len(AMBIGUITY_TYPES)]
        task_id = f"nondecidable_{amb_type['type']}_{i:03d}"

        task = CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command="python -m pytest -xvs ${TEST_FILE}",
            description=amb_type["description"],
            target_files=[f"src/module_{i % 10}/task_{i}.py"],
            metadata={
                "source": "diagnostic_non_decidable",
                "ambiguity_type": amb_type["type"],
                "ambiguity": amb_type["ambiguity"],
                "has_single_correct_answer": False,
            },
            benchmark_source="diagnostic_non_decidable",
        )
        tasks.append(task)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "non_decidable_50.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks
