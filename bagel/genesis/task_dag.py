"""Task DAG — directed acyclic graph for Genesis task dependencies.

Validates and manages task ordering invariants:
- No cycles in the dependency graph
- All declared dependencies exist
- No orphan tasks (all tasks reachable from root)
- Budget constraints respected
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bagel.schemas.base import new_id


@dataclass
class TaskNode:
    id: str
    phase_id: str
    name: str
    status: str = "pending"  # pending, running, completed, failed, skipped
    depends_on: list[str] = field(default_factory=list)
    budget_tokens: int = 0
    result: dict[str, Any] | None = None


class TaskDAG:
    """Manages Genesis task dependencies with invariant checking."""

    def __init__(self, max_pending_budget_tokens: int | None = None) -> None:
        self.tasks: dict[str, TaskNode] = {}
        self.max_pending_budget_tokens = max_pending_budget_tokens

    def add_task(self, task: TaskNode) -> None:
        self.tasks[task.id] = task

    def add_dependency(self, task_id: str, depends_on_id: str) -> None:
        if task_id not in self.tasks:
            raise ValueError(f"Task {task_id} not found")
        if depends_on_id not in self.tasks:
            raise ValueError(f"Dependency task {depends_on_id} not found")
        task = self.tasks[task_id]
        if depends_on_id not in task.depends_on:
            task.depends_on.append(depends_on_id)

    def ready_tasks(self) -> list[TaskNode]:
        """Return tasks whose dependencies are all completed."""
        ready = []
        for task in self.tasks.values():
            if task.status != "pending":
                continue
            if all(
                self.tasks[dep_id].status == "completed"
                for dep_id in task.depends_on
                if dep_id in self.tasks
            ):
                ready.append(task)
        return sorted(ready, key=lambda t: t.id)

    def validate_invariants(self) -> list[str]:
        """Check all DAG invariants. Returns list of violations (empty = valid)."""
        violations: list[str] = []

        # 1. All dependencies exist
        for task in self.tasks.values():
            for dep_id in task.depends_on:
                if dep_id not in self.tasks:
                    violations.append(f"Task {task.id} depends on non-existent {dep_id}")

        # 2. No cycles (DFS-based)
        if self._has_cycle():
            violations.append("Dependency cycle detected")

        # 3. No orphan tasks (all reachable from root tasks)
        roots = {t.id for t in self.tasks.values() if not t.depends_on}
        if not roots and self.tasks:
            violations.append("No root tasks found (all tasks have dependencies)")

        # 4. Budget constraint: total budget of pending+running tasks doesn't exceed configured limit
        total_budget = sum(t.budget_tokens for t in self.tasks.values() if t.status in ("pending", "running"))
        if self.max_pending_budget_tokens is not None and total_budget > self.max_pending_budget_tokens:
            violations.append(
                f"Pending budget {total_budget} exceeds limit {self.max_pending_budget_tokens} tokens"
            )

        return violations

    def _has_cycle(self) -> bool:
        WHITE, GRAY, BLACK = 0, 1, 2
        colors = {tid: WHITE for tid in self.tasks}

        def dfs(node_id: str) -> bool:
            colors[node_id] = GRAY
            task = self.tasks[node_id]
            for dep_id in task.depends_on:
                if dep_id not in colors:
                    continue
                if colors[dep_id] == GRAY:
                    return True
                if colors[dep_id] == WHITE and dfs(dep_id):
                    return True
            colors[node_id] = BLACK
            return False

        for tid in self.tasks:
            if colors[tid] == WHITE:
                if dfs(tid):
                    return True
        return False

    def topological_order(self) -> list[str]:
        """Return task IDs in topological order."""
        visited: set[str] = set()
        order: list[str] = []

        def visit(tid: str) -> None:
            if tid in visited:
                return
            visited.add(tid)
            task = self.tasks[tid]
            for dep_id in sorted(task.depends_on):
                if dep_id in self.tasks:
                    visit(dep_id)
            order.append(tid)

        for tid in sorted(self.tasks):
            visit(tid)
        return order

    def mark_completed(self, task_id: str, result: dict[str, Any] | None = None) -> None:
        if task_id in self.tasks:
            self.tasks[task_id].status = "completed"
            self.tasks[task_id].result = result

    def mark_failed(self, task_id: str) -> None:
        if task_id in self.tasks:
            self.tasks[task_id].status = "failed"

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for task in self.tasks.values():
            counts[task.status] = counts.get(task.status, 0) + 1
        return counts

    @classmethod
    def from_phase_tasks(cls, phase_id: str, task_specs: list[dict[str, Any]]) -> "TaskDAG":
        """Build a DAG from a list of task spec dicts."""
        dag = cls()
        for spec in task_specs:
            task = TaskNode(
                id=spec.get("id", new_id("gtask")),
                phase_id=phase_id,
                name=spec.get("name", "unnamed"),
                depends_on=spec.get("depends_on", []),
                budget_tokens=spec.get("budget_tokens", 0),
            )
            dag.add_task(task)
        return dag
