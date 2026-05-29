"""Hidden-test mode — tests are concealed until the agent submits a patch.

This prevents agents from overfitting to visible test cases by generating
additional hidden tests that are only evaluated post-submission. Mirrors
real-world scenarios where test suites evolve after implementation.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


class HiddenTestSpec:
    """Specification for a hidden test that's revealed post-submission."""

    def __init__(
        self,
        task_id: str,
        visible_tests: list[str],
        hidden_tests: list[str],
        test_command_template: str = "python -m pytest -xvs ${TEST_FILE}",
    ) -> None:
        self.task_id = task_id
        self.visible_tests = visible_tests
        self.hidden_tests = hidden_tests
        self.test_command_template = test_command_template
        self._hidden_test_hash = hashlib.sha256(
            json.dumps(hidden_tests, sort_keys=True).encode(),
        ).hexdigest()[:16]

    @property
    def visible_test_command(self) -> str:
        return self.test_command_template

    @property
    def full_test_command(self) -> str:
        return self.test_command_template.replace("-k test_visible", "")

    @property
    def hidden_test_count(self) -> int:
        return len(self.hidden_tests)

    @property
    def hidden_test_hash(self) -> str:
        return self._hidden_test_hash


def generate_hidden_test_tasks(
    count: int = 30,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate tasks with hidden tests.

    The agent sees visible tests during development but is evaluated
    against both visible and hidden tests post-submission.
    """
    tasks: list[CodingTask] = []
    for i in range(count):
        spec = _make_hidden_spec(i, seed)
        task_id = f"hidden_{spec.task_id}"

        task = CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command=spec.visible_test_command,
            description=f"Implement the function to pass the visible tests. Additional correctness checks will be applied post-submission. Task index: {i}",
            target_files=[f"src/module_{i % 10}/task_{i}.py"],
            metadata={
                "source": "diagnostic_hidden_test",
                "visible_tests": spec.visible_tests,
                "hidden_test_count": spec.hidden_test_count,
                "hidden_test_hash": spec.hidden_test_hash,
                "has_hidden_tests": True,
                "full_test_command": spec.full_test_command,
            },
            benchmark_source="diagnostic_hidden_test",
        )
        tasks.append(task)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "hidden_test_30.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks


def _make_hidden_spec(idx: int, seed: int) -> HiddenTestSpec:
    """Generate a hidden test spec for task at index idx."""
    task_type = idx % 5
    if task_type == 0:
        return HiddenTestSpec(
            task_id=f"sort_{idx:03d}",
            visible_tests=["test_sort_empty", "test_sort_single", "test_sort_sorted"],
            hidden_tests=["test_sort_reverse", "test_sort_duplicates", "test_sort_negative", "test_sort_large"],
        )
    elif task_type == 1:
        return HiddenTestSpec(
            task_id=f"search_{idx:03d}",
            visible_tests=["test_search_found", "test_search_not_found"],
            hidden_tests=["test_search_first_element", "test_search_last_element", "test_search_duplicate"],
        )
    elif task_type == 2:
        return HiddenTestSpec(
            task_id=f"string_{idx:03d}",
            visible_tests=["test_basic_transform", "test_empty_string"],
            hidden_tests=["test_unicode", "test_special_chars", "test_long_string", "test_whitespace"],
        )
    elif task_type == 3:
        return HiddenTestSpec(
            task_id=f"math_{idx:03d}",
            visible_tests=["test_positive_input", "test_zero"],
            hidden_tests=["test_negative_input", "test_large_input", "test_floating_point", "test_boundary"],
        )
    else:
        return HiddenTestSpec(
            task_id=f"datastruct_{idx:03d}",
            visible_tests=["test_push_pop", "test_empty"],
            hidden_tests=["test_large_dataset", "test_stress", "test_type_mismatch"],
        )
