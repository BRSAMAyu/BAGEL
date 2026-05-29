"""Tier A: Synthetic 100 — generated coding tasks with known solutions.

Each task has a deterministic correct patch. Used to verify basic correctness
of the BAGEL pipeline (belief formation, action execution, test validation).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


TEMPLATES: list[dict[str, Any]] = [
    {
        "category": "fix_typo",
        "description_template": "Fix the typo in the function name: `{original}` should be `{corrected}`.",
        "difficulty": "trivial",
        "solution_type": "single_line_replace",
    },
    {
        "category": "off_by_one",
        "description_template": "Fix the off-by-one error in the loop boundary.",
        "difficulty": "easy",
        "solution_type": "single_line_replace",
    },
    {
        "category": "missing_import",
        "description_template": "Add the missing import for `{module}`.",
        "difficulty": "easy",
        "solution_type": "insert_line",
    },
    {
        "category": "wrong_operator",
        "description_template": "Change `{wrong_op}` to `{correct_op}` in the conditional.",
        "difficulty": "easy",
        "solution_type": "single_line_replace",
    },
    {
        "category": "missing_return",
        "description_template": "The function `{func}` is missing a return statement.",
        "difficulty": "easy",
        "solution_type": "insert_line",
    },
    {
        "category": "exception_type",
        "description_template": "Change `{wrong_exc}` to `{correct_exc}` in the except clause.",
        "difficulty": "easy",
        "solution_type": "single_line_replace",
    },
    {
        "category": "list_comprehension",
        "description_template": "Rewrite the for loop as a list comprehension in `{func}`.",
        "difficulty": "medium",
        "solution_type": "multi_line_replace",
    },
    {
        "category": "dict_merge",
        "description_template": "Use dict unpacking to merge two dictionaries in `{func}`.",
        "difficulty": "medium",
        "solution_type": "multi_line_replace",
    },
    {
        "category": "f_string",
        "description_template": "Convert the `.format()` call to an f-string in `{func}`.",
        "difficulty": "easy",
        "solution_type": "single_line_replace",
    },
    {
        "category": "type_hint",
        "description_template": "Add type hints to function `{func}`.",
        "difficulty": "medium",
        "solution_type": "multi_line_replace",
    },
]


def generate_synthetic_tasks(
    count: int = 100,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate synthetic coding tasks with known solutions.

    Each task includes:
    - A description of what to fix
    - An expected test command
    - Metadata with solution verification info
    """
    import random
    rng = random.Random(seed)

    tasks: list[CodingTask] = []
    for i in range(count):
        template = TEMPLATES[i % len(TEMPLATES)]
        variant = _generate_variant(template, i, rng)

        task_id = f"synth_{template['category']}_{i:03d}"
        task = CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command="python -m pytest -xvs ${TEST_FILE} -k test_solution",
            description=variant["description"],
            target_files=[variant["target_file"]],
            metadata={
                "source": "diagnostic_synthetic",
                "category": template["category"],
                "difficulty": template["difficulty"],
                "solution_type": template["solution_type"],
                "expected_patch_hash": variant["patch_hash"],
                "variant_data": variant,
            },
            benchmark_source="diagnostic_synthetic",
        )
        tasks.append(task)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "synthetic_100.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks


def _generate_variant(template: dict[str, Any], idx: int, rng: random.Random) -> dict[str, Any]:
    category = template["category"]
    target_file = f"src/module_{idx % 10}/task_{idx}.py"

    funcs = [f"func_{chr(97 + (idx % 26))}", f"process_{idx % 20}", f"handle_{idx % 15}"]
    func = funcs[idx % len(funcs)]

    modules = ["os", "sys", "json", "collections", "itertools", "pathlib", "typing", "dataclasses"]
    module = modules[idx % len(modules)]

    variants = {
        "fix_typo": {
            "description": f"Fix the typo in the function name in {target_file}: `calculat_{idx}` should be `calculate_{idx}`.",
            "original": f"calculat_{idx}",
            "corrected": f"calculate_{idx}",
        },
        "off_by_one": {
            "description": f"Fix the off-by-one error in the loop in {target_file}: range should end at {idx + 1}, not {idx}.",
        },
        "missing_import": {
            "description": f"Add the missing import `from {module} import {func}` in {target_file}.",
            "module": module,
        },
        "wrong_operator": {
            "description": f"Change `>` to `>=` in the conditional in {target_file} function {func}.",
            "wrong_op": ">",
            "correct_op": ">=",
        },
        "missing_return": {
            "description": f"The function `{func}` in {target_file} computes a result but never returns it.",
            "func": func,
        },
        "exception_type": {
            "description": f"Change `except Exception` to `except ValueError` in {target_file} function {func}.",
            "wrong_exc": "Exception",
            "correct_exc": "ValueError",
        },
        "list_comprehension": {
            "description": f"Rewrite the for loop in `{func}` in {target_file} as a list comprehension.",
            "func": func,
        },
        "dict_merge": {
            "description": f"Use `{{**a, **b}}` dict unpacking in `{func}` in {target_file} to merge two dicts.",
            "func": func,
        },
        "f_string": {
            "description": f"Convert the `.format()` call in `{func}` in {target_file} to an f-string.",
            "func": func,
        },
        "type_hint": {
            "description": f"Add type hints to function `{func}` in {target_file}.",
            "func": func,
        },
    }

    variant = variants.get(category, {"description": f"Fix the bug in {target_file}"})
    variant["target_file"] = target_file
    variant["category"] = category

    patch_content = f"--- a/{target_file}\n+++ b/{target_file}\n{json.dumps(variant)}"
    variant["patch_hash"] = hashlib.sha256(patch_content.encode()).hexdigest()[:16]

    return variant
