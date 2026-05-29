"""Agent Orchestrator — dynamic hierarchy based on task complexity.

Selects execution strategy from single-agent (zero coordination) to
full swarm (planner/worker/reviewer/integrator) based on file count,
module span, and risk score.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from bagel.models.router import TaskAnalysis


class Strategy(str, Enum):
    SINGLE = "single"
    PLANNER_WORKER = "planner_worker"
    FULL_SWARM = "full_swarm"


@dataclass
class AgentTask:
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    description: str = ""
    target_files: list[str] = field(default_factory=list)
    strategy: Strategy = Strategy.SINGLE
    status: str = "pending"
    result: dict[str, Any] | None = None


@dataclass
class Partition:
    worker_id: str
    files: list[str]


class ExecutionHook(Protocol):
    def on_task_start(self, task: AgentTask) -> None: ...
    def on_task_complete(self, task: AgentTask) -> None: ...


class AgentOrchestrator:
    """Dynamic hierarchy orchestrator for parallel agent execution."""

    def __init__(self, max_workers: int = 4) -> None:
        self._max_workers = max_workers
        self._tasks: list[AgentTask] = []
        self._hooks: list[ExecutionHook] = []

    def add_hook(self, hook: ExecutionHook) -> None:
        self._hooks.append(hook)

    def analyze(self, analysis: TaskAnalysis) -> Strategy:
        """Select execution strategy based on task complexity."""
        file_count = analysis.file_count
        module_span = analysis.dependency_depth

        if file_count <= 1:
            return Strategy.SINGLE
        elif file_count <= 3 and module_span <= 1:
            return Strategy.PLANNER_WORKER
        else:
            return Strategy.FULL_SWARM

    def partition(self, files: list[str], strategy: Strategy) -> list[Partition]:
        """Split files among workers for parallel execution."""
        if strategy == Strategy.SINGLE:
            return [Partition(worker_id="worker-0", files=files)]

        n_workers = min(self._max_workers, max(1, len(files)))
        chunks: list[list[str]] = [[] for _ in range(n_workers)]
        for i, f in enumerate(files):
            chunks[i % n_workers].append(f)

        return [
            Partition(worker_id=f"worker-{i}", files=chunk)
            for i, chunk in enumerate(chunks) if chunk
        ]

    def submit(self, description: str, analysis: TaskAnalysis) -> AgentTask:
        """Create and queue a new agent task."""
        strategy = self.analyze(analysis)
        task = AgentTask(
            description=description,
            target_files=analysis.file_paths or [],
            strategy=strategy,
        )
        self._tasks.append(task)
        return task

    def execute(self, task: AgentTask) -> AgentTask:
        """Execute a task using the chosen strategy."""
        for hook in self._hooks:
            hook.on_task_start(task)

        task.status = "running"

        partitions = self.partition(task.target_files, task.strategy)

        # Simulate parallel execution (in production, these would be actual
        # subprocess workers in shadow worktrees)
        results: list[dict[str, Any]] = []
        for part in partitions:
            results.append({
                "worker_id": part.worker_id,
                "files_processed": part.files,
                "status": "success",
                "changes": {},
            })

        task.result = {
            "strategy": task.strategy.value,
            "partitions": len(partitions),
            "worker_results": results,
        }
        task.status = "completed"

        for hook in self._hooks:
            hook.on_task_complete(task)

        return task

    @property
    def tasks(self) -> list[AgentTask]:
        return list(self._tasks)
