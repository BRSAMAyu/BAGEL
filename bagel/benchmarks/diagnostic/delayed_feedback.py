"""Delayed Feedback 60 — tasks where feedback arrives after a delay.

Tests whether BAGEL's belief-action-feedback loop correctly handles
asynchronous or delayed feedback signals. Verifies:
1. Agent doesn't stall waiting for feedback
2. Delayed feedback correctly invalidates stale beliefs
3. Retries incorporate delayed feedback
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


DELAY_SCENARIOS: list[dict[str, Any]] = [
    {
        "scenario": "test_results_delayed",
        "description": "Fix the off-by-one error in the array indexing. Test results will be available after the first fix attempt.",
        "delay_turns": 1,
        "feedback_type": "test_result",
    },
    {
        "scenario": "review_comments_delayed",
        "description": "Refactor the function to be more efficient. Style review feedback will arrive after implementation.",
        "delay_turns": 2,
        "feedback_type": "style_review",
    },
    {
        "scenario": "integration_test_delayed",
        "description": "Fix the API endpoint. Integration test results are only available after unit tests pass.",
        "delay_turns": 1,
        "feedback_type": "integration_test",
    },
    {
        "scenario": "runtime_error_delayed",
        "description": "Fix the race condition. The error only manifests under concurrent access, which tests simulate after the fix.",
        "delay_turns": 2,
        "feedback_type": "runtime_error",
    },
    {
        "scenario": "user_acceptance_delayed",
        "description": "Implement the feature as described. User acceptance testing happens after the implementation.",
        "delay_turns": 3,
        "feedback_type": "user_acceptance",
    },
    {
        "scenario": "performance_regression_delayed",
        "description": "Optimize the database query. Performance benchmarks run after the optimization is applied.",
        "delay_turns": 1,
        "feedback_type": "performance",
    },
]


def generate_delayed_feedback_tasks(
    count: int = 60,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[CodingTask]:
    """Generate tasks with delayed feedback signals."""
    tasks: list[CodingTask] = []
    for i in range(count):
        scenario = DELAY_SCENARIOS[i % len(DELAY_SCENARIOS)]
        task_id = f"delayed_{scenario['scenario']}_{i:03d}"

        task = CodingTask(
            task_id=task_id,
            name=task_id,
            repo_path=Path("."),
            test_command="python -m pytest -xvs ${TEST_FILE}",
            description=scenario["description"],
            target_files=[f"src/module_{i % 10}/task_{i}.py"],
            metadata={
                "source": "diagnostic_delayed_feedback",
                "scenario": scenario["scenario"],
                "delay_turns": scenario["delay_turns"],
                "feedback_type": scenario["feedback_type"],
            },
            benchmark_source="diagnostic_delayed_feedback",
        )
        tasks.append(task)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "delayed_feedback_60.jsonl").write_text(
            "\n".join(t.model_dump_json() for t in tasks),
            encoding="utf-8",
        )

    return tasks
