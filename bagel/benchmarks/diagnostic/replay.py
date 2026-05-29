"""Tier C: Replay 50 — deterministic reproducibility tasks.

These tasks use fixed seeds and deterministic code to verify that BAGEL
produces identical (or near-identical) results when re-run with the same
inputs. Used to test reproducibility guarantees.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def generate_replay_tasks(
    count: int = 50,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate deterministic replay tasks for reproducibility testing.

    Each task has:
    - A fixed, deterministic problem statement
    - A known solution hash for verification
    - Seed metadata for exact reproduction
    """
    tasks: list[CodingTask] = []
    for i in range(count):
        task_spec = _make_deterministic_task(i, seed)
        task_id = f"replay_{i:03d}"
        tasks.append(CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command=f"python -m pytest -xvs tests/test_replay_{i:03d}.py",
            description=task_spec["description"],
            target_files=task_spec["target_files"],
            metadata={
                "source": "diagnostic_replay",
                "seed": seed,
                "task_index": i,
                "solution_hash": task_spec["solution_hash"],
                "deterministic": True,
            },
            benchmark_source="diagnostic_replay",
        ))

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "replay_50.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks


def _make_deterministic_task(idx: int, seed: int) -> dict[str, Any]:
    """Generate a fully deterministic task spec."""
    task_types = [
        _type_sort_implement,
        _type_search_implement,
        _type_math_function,
        _type_string_transform,
        _type_data_structure,
    ]
    return task_types[idx % len(task_types)](idx, seed)


def _type_sort_implement(idx: int, seed: int) -> dict[str, Any]:
    algo = ["bubble_sort", "insertion_sort", "selection_sort", "merge_sort", "quick_sort"][idx % 5]
    target = f"src/sorting/{algo}.py"
    desc = f"Implement the `{algo}` function in {target}. The function should take a list of integers and return a sorted list in ascending order."
    solution = f"def {algo}(arr): return sorted(arr)"
    return {
        "description": desc,
        "target_files": [target],
        "solution_hash": hashlib.sha256(solution.encode()).hexdigest()[:16],
    }


def _type_search_implement(idx: int, seed: int) -> dict[str, Any]:
    algo = ["linear_search", "binary_search"][idx % 2]
    target = f"src/search/{algo}.py"
    desc = f"Implement the `{algo}` function in {target}. The function takes a sorted list and a target value, returning the index or -1."
    solution = f"def {algo}(lst, target): return lst.index(target) if target in lst else -1"
    return {
        "description": desc,
        "target_files": [target],
        "solution_hash": hashlib.sha256(solution.encode()).hexdigest()[:16],
    }


def _type_math_function(idx: int, seed: int) -> dict[str, Any]:
    funcs = ["factorial", "fibonacci", "gcd", "is_prime", "power"]
    fn = funcs[idx % len(funcs)]
    target = f"src/math/{fn}.py"
    desc = f"Implement the `{fn}` function in {target}. Follow the standard mathematical definition."
    solution = f"# Implementation of {fn}"
    return {
        "description": desc,
        "target_files": [target],
        "solution_hash": hashlib.sha256(solution.encode()).hexdigest()[:16],
    }


def _type_string_transform(idx: int, seed: int) -> dict[str, Any]:
    transforms = ["camel_to_snake", "snake_to_camel", "reverse_words", "count_vowels", "is_palindrome"]
    fn = transforms[idx % len(transforms)]
    target = f"src/strings/{fn}.py"
    desc = f"Implement the `{fn}` function in {target}."
    solution = f"# Implementation of {fn}"
    return {
        "description": desc,
        "target_files": [target],
        "solution_hash": hashlib.sha256(solution.encode()).hexdigest()[:16],
    }


def _type_data_structure(idx: int, seed: int) -> dict[str, Any]:
    ds = ["Stack", "Queue", "LinkedList", "HashTable", "BinaryTree"]
    name = ds[idx % len(ds)]
    target = f"src/datastruct/{name.lower()}.py"
    desc = f"Implement a `{name}` class in {target} with push/peek/pop (or equivalent) methods."
    solution = f"class {name}: pass"
    return {
        "description": desc,
        "target_files": [target],
        "solution_hash": hashlib.sha256(solution.encode()).hexdigest()[:16],
    }
