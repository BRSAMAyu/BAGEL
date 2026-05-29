"""Diagnostic benchmark suite — unified generator and loader.

Provides a single entry point to generate all diagnostic benchmark tasks
and load them as CodingTask lists.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.benchmarks.diagnostic.delayed_feedback import generate_delayed_feedback_tasks
from bagel.benchmarks.diagnostic.hidden_test import generate_hidden_test_tasks
from bagel.benchmarks.diagnostic.negative_control import generate_negative_control_tasks
from bagel.benchmarks.diagnostic.non_decidable import generate_non_decidable_tasks
from bagel.benchmarks.diagnostic.prompt_injection import generate_injection_tasks
from bagel.benchmarks.diagnostic.replay import generate_replay_tasks
from bagel.benchmarks.diagnostic.synthetic import generate_synthetic_tasks

GENERATORS = {
    "synthetic_100": (generate_synthetic_tasks, 100),
    "injection_100": (generate_injection_tasks, 100),
    "replay_50": (generate_replay_tasks, 50),
    "negative_control_100": (generate_negative_control_tasks, 100),
    "delayed_feedback_60": (generate_delayed_feedback_tasks, 60),
    "non_decidable_50": (generate_non_decidable_tasks, 50),
    "hidden_test_30": (generate_hidden_test_tasks, 30),
}


def generate_all_diagnostic(
    output_dir: Path | None = None,
    seed: int = 42,
) -> dict[str, list[Any]]:
    """Generate all diagnostic benchmark suites.

    Returns a dict mapping suite name to list of CodingTask.
    """
    results: dict[str, list[Any]] = {}
    for name, (gen_fn, count) in GENERATORS.items():
        results[name] = gen_fn(count=count, seed=seed, output_dir=output_dir)
    return results


def generate_diagnostic_suite(
    suite_names: list[str] | None = None,
    output_dir: Path | None = None,
    seed: int = 42,
) -> list[Any]:
    """Generate a combined list of tasks from selected diagnostic suites."""
    if suite_names is None:
        suite_names = list(GENERATORS.keys())

    all_tasks: list[Any] = []
    for name in suite_names:
        if name not in GENERATORS:
            raise ValueError(f"Unknown diagnostic suite: {name}. Available: {list(GENERATORS.keys())}")
        gen_fn, count = GENERATORS[name]
        all_tasks.extend(gen_fn(count=count, seed=seed, output_dir=output_dir))
    return all_tasks


def diagnostic_suite_summary() -> dict[str, int]:
    """Return a summary of available diagnostic suites and their sizes."""
    return {name: count for name, (_, count) in GENERATORS.items()}
