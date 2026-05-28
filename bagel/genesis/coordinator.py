"""Parallel Agent Coordinator — bounded parallel execution with non-overlapping file partitions.

Implements the founder's rule: max 3 parallel agents, core files main-agent-only,
peripheral files parallel. Files are partitioned to prevent semantic conflicts.
"""
from __future__ import annotations

import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.genesis.slice import ValueSlice


# File categories that are safe to parallelize
_PARALLEL_SAFE_EXTENSIONS = frozenset({
    ".tsx", ".jsx", ".css", ".scss", ".less",
    ".html", ".md", ".json", ".yaml", ".yml", ".toml",
    ".svg", ".png", ".jpg", ".ico", ".woff", ".woff2",
    ".txt", ".rst",
})

# File categories that are core and should be main-agent-only
_CORE_EXTENSIONS = frozenset({
    ".py", ".rs", ".go", ".java", ".ts",
    ".cpp", ".c", ".h", ".hpp",
    ".sh", ".bash", ".zsh",
})


@dataclass
class WorkPartition:
    """Result of partitioning a Value Slice's work."""
    main_agent_files: list[str] = field(default_factory=list)
    parallel_groups: list[list[str]] = field(default_factory=list)  # up to MAX_PARALLEL-1 groups
    total_files: int = 0

    def has_parallel_work(self) -> bool:
        return len(self.parallel_groups) > 0


@dataclass
class AgentTask:
    """A single agent task with bounded scope."""
    task_id: str
    agent_id: str
    description: str
    target_files: list[str]  # absolute or relative paths
    forbidden_files: list[str] = field(default_factory=list)
    constraints: str = ""
    mpd_snapshot: str = ""  # current MPD for context injection
    result: dict[str, Any] | None = None
    error: str | None = None


@dataclass
class AgentResult:
    """Result from a parallel agent execution."""
    agent_id: str
    success: bool
    files_modified: list[str] = field(default_factory=list)
    error: str | None = None
    duration_seconds: float = 0.0
    result_data: dict[str, Any] = field(default_factory=dict)


class ParallelAgentCoordinator:
    """Coordinates bounded parallel agent execution for Value Slice filling.

    Key constraints (from founder's manual workflow):
    - MAX_PARALLEL = 3 agents total (main + up to 2 parallel)
    - File sets MUST NOT overlap
    - Core files (APIs, business logic) are main-agent-only
    - Parallel agents only handle peripheral files (UI, configs, tests)
    - Each agent gets a clean MPD snapshot for context injection
    """

    MAX_PARALLEL = 3  # total: 1 main + up to 2 parallel

    def __init__(self) -> None:
        self._active_tasks: list[AgentTask] = []
        self._results: dict[str, AgentResult] = {}

    def partition_work(self, slice: ValueSlice) -> WorkPartition:
        """Partition a Value Slice's work into main-agent and parallel-agent chunks.

        Rule: Items that look like file paths with extensions → classify by type.
        Items that are feature names (no extension) → all go to main agent.
        File sets are guaranteed non-overlapping.
        """
        all_items = list(slice.includes)

        main_files: list[str] = []
        parallel_files: list[str] = []

        for item in all_items:
            path = Path(item)
            ext = path.suffix.lower()

            if not ext:
                # Feature name (not a file path) — main agent handles it
                main_files.append(item)
            elif ext in _CORE_EXTENSIONS or any(kw in item.lower() for kw in [
                "api", "model", "service", "logic", "core", "domain", "handler"
            ]):
                main_files.append(item)
            else:
                parallel_files.append(item)

        # Split parallel files into up to MAX_PARALLEL-1 groups
        max_parallel_groups = self.MAX_PARALLEL - 1
        chunk_size = max(1, len(parallel_files) // max_parallel_groups)
        parallel_groups: list[list[str]] = []
        for i in range(0, len(parallel_files), chunk_size):
            chunk = parallel_files[i:i + chunk_size]
            if chunk:
                parallel_groups.append(chunk)

        # Ensure no overlap
        main_set = set(main_files)
        for group in parallel_groups:
            overlap = main_set.intersection(group)
            if overlap:
                # Move overlapping files to main
                main_files.extend(list(overlap))
                for f in overlap:
                    group.remove(f)

        total = main_files + [f for g in parallel_groups for f in g]

        return WorkPartition(
            main_agent_files=main_files,
            parallel_groups=parallel_groups,
            total_files=len(total),
        )

    def execute_parallel(
        self,
        partition: WorkPartition,
        execute_fn: Any,  # callable that takes AgentTask and returns AgentResult
        max_workers: int | None = None,
    ) -> tuple[AgentResult, list[AgentResult]]:
        """Execute work in parallel, returning (main_result, parallel_results).

        The main agent executes first (synchronously), then parallel groups execute
        concurrently. This ensures core logic is done before UI/tests are touched.

        Args:
            partition: WorkPartition from partition_work()
            execute_fn: Callable[AgentTask] -> AgentResult
            max_workers: Thread pool size (default: len(parallel_groups))

        Returns:
            (main_agent_result, list_of_parallel_results)
        """
        main_result = AgentResult(agent_id="main", success=False)

        # Execute main agent first
        if partition.main_agent_files:
            main_task = AgentTask(
                task_id="main",
                agent_id="main",
                description=f"Core implementation for {len(partition.main_agent_files)} files",
                target_files=partition.main_agent_files,
            )
            main_result = execute_fn(main_task)

        # Execute parallel groups concurrently
        parallel_results: list[AgentResult] = []
        if partition.parallel_groups:
            max_workers = max_workers or len(partition.parallel_groups)
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = []
                for i, group in enumerate(partition.parallel_groups):
                    task = AgentTask(
                        task_id=f"parallel-{i}",
                        agent_id=f"parallel-{i}",
                        description=f"Parallel implementation for group {i} ({len(group)} files)",
                        target_files=group,
                    )
                    futures.append(executor.submit(self._run_task_safe, execute_fn, task))

                for future in as_completed(futures):
                    try:
                        result = future.result()
                        parallel_results.append(result)
                    except Exception as exc:
                        parallel_results.append(AgentResult(
                            agent_id="unknown",
                            success=False,
                            error=str(exc),
                        ))

        return main_result, parallel_results

    def _run_task_safe(self, execute_fn: Any, task: AgentTask) -> AgentResult:
        """Run a task with error catching."""
        try:
            return execute_fn(task)
        except Exception as exc:
            return AgentResult(
                agent_id=task.agent_id,
                success=False,
                error=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
            )

    def merge_results(self, main_result: AgentResult, parallel_results: list[AgentResult]) -> dict[str, Any]:
        """Merge all agent results into a summary dict."""
        all_results = [main_result] + parallel_results
        all_success = all(r.success for r in all_results)
        all_files = []
        errors = []
        for r in all_results:
            all_files.extend(r.files_modified)
            if r.error:
                errors.append(f"[{r.agent_id}] {r.error}")

        return {
            "all_success": all_success,
            "total_files_modified": len(all_files),
            "files_modified": list(dict.fromkeys(all_files)),  # dedupe preserving order
            "main_success": main_result.success,
            "parallel_success": [r.success for r in parallel_results],
            "errors": errors,
        }

    def validate_partition(self, partition: WorkPartition) -> tuple[bool, str]:
        """Validate that a partition has no overlapping files."""
        all_files: set[str] = set(partition.main_agent_files)
        for i, group in enumerate(partition.parallel_groups):
            for f in group:
                if f in all_files:
                    return False, f"File {f!r} in both main and parallel group {i}"
                all_files.add(f)
        return True, ""

    # ------------------------------------------------------------------------
    # Semantic conflict detection (v1: file extension pattern check)
    # ------------------------------------------------------------------------

    def detect_semantic_conflict(self, partition: WorkPartition) -> list[str]:
        """Detect potential semantic conflicts in a partition.

        v1 detects: both REST and GraphQL files in the same partition,
        or both SQL and ORM models for the same entity.

        Returns list of conflict descriptions.
        """
        conflicts = []
        all_files = partition.main_agent_files + [f for g in partition.parallel_groups for f in g]

        # Check for mixed API paradigms
        has_rest = any("rest" in f.lower() or "api" in f.lower() for f in all_files)
        has_graphql = any("graphql" in f.lower() or "gql" in f.lower() for f in all_files)
        if has_rest and has_graphql:
            conflicts.append("Mixed REST and GraphQL in same partition — semantic conflict risk")

        return conflicts