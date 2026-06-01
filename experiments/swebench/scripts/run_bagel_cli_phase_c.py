#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3]))

from bagel.evaluation.external_cli import ExternalCLIAgent, ExternalCLIRunner
from bagel.schemas.task import CodingTask


def load_tasks(path: Path) -> tuple[str, list[CodingTask]]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return path.stem, []
    if text.startswith("{"):
        payload = json.loads(text)
        items = payload.get("tasks") or payload.get("instances")
        if not isinstance(items, list):
            raise ValueError(f"Expected suite object with tasks/instances: {path}")
        return str(payload.get("suite_id") or path.stem), [_task_from_row(row) for row in items]
    if text.startswith("["):
        return path.stem, [_task_from_row(row) for row in json.loads(text)]
    return path.stem, [_task_from_row(json.loads(line)) for line in text.splitlines() if line.strip()]


def _task_from_row(row: dict) -> CodingTask:
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    raw = metadata.get("raw") if isinstance(metadata.get("raw"), dict) else {}
    task_id = row.get("task_id") or row.get("instance_id") or raw.get("instance_id")
    description = row.get("description") or row.get("problem_statement") or raw.get("problem_statement") or ""
    repo_path = row.get("repo_path") or metadata.get("repo_path") or raw.get("repo_path")
    if not task_id:
        raise ValueError(f"Missing task_id/instance_id: {row}")
    if not repo_path:
        raise ValueError(f"Missing repo_path for {task_id}")
    return CodingTask(
        task_id=str(task_id),
        name=str(row.get("name") or task_id),
        repo_path=Path(repo_path),
        test_command=str(row.get("test_command") or "python -m pytest -q"),
        description=str(description),
        target_files=[],
        base_commit=row.get("base_commit") or metadata.get("base_commit") or raw.get("base_commit"),
        metadata={
            "repo": row.get("repo") or metadata.get("repo") or raw.get("repo"),
            "source": "swebench_phase_c",
        },
        benchmark_source="swebench",
        evaluation_spec={"prediction_format": "model_patch"},
    )


def build_bagel_cli_agent(args: argparse.Namespace) -> ExternalCLIAgent:
    command = [
        sys.executable,
        "-m",
        "bagel.cli.main",
        "exec",
        "--prompt",
        "{prompt}",
        "--task-id",
        "{task_id}",
        "--mode",
        args.permission_mode,
        "--eval-trace",
        "{eval_trace_path}",
    ]
    if args.config:
        command.extend(["--config", str(Path(args.config).resolve())])
    if args.model:
        command.extend(["--model", args.model])
    if args.fast:
        command.append("--fast")
    if args.full:
        command.append("--full")
    return ExternalCLIAgent(
        name=args.agent_name,
        command=command,
        timeout_seconds=args.timeout_seconds,
        max_budget_usd=args.max_budget_usd,
        env_allowlist=[
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "MINIMAX_API_KEY",
            "GLM_API_KEY",
            "DEEPSEEK_API_KEY",
            "BAGEL_CONFIG",
        ],
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[3])},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase C BAGEL CLI black-box SWE-bench predictions.")
    parser.add_argument("--instances", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("runs/swebench_bagel_cli_phase_c/predictions.jsonl"))
    parser.add_argument("--config", type=str, default="configs/minimax_executor.yaml", help="BAGEL runtime/model config")
    parser.add_argument("--model", type=str, default=None, help="Executor model override")
    parser.add_argument("--agent-name", type=str, default="bagel_cli_blackbox")
    parser.add_argument("--permission-mode", type=str, default="bypass")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--max-budget-usd", type=float, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--append", action="store_true")
    parser.add_argument("--redo-existing", action="store_true")
    parser.add_argument("--skip-harness", action="store_true")
    parser.add_argument("--dataset-name", type=str, default="princeton-nlp/SWE-bench_Verified")
    parser.add_argument("--harness-workers", type=int, default=4)
    parser.add_argument("--runs-dir", type=Path, default=Path("runs/swebench_bagel_cli_phase_c/workspaces"))
    parser.add_argument("--disk-limit-mb", type=int, default=50_000)
    parser.add_argument("--fast", action="store_true", help="Use BAGEL CLI fast path")
    parser.add_argument("--full", action="store_true", help="Use BAGEL CLI full attribution path")
    args = parser.parse_args()

    suite_id, tasks = load_tasks(args.instances)
    agent = build_bagel_cli_agent(args)
    manifest = ExternalCLIRunner(runs_dir=args.runs_dir, disk_limit_mb=args.disk_limit_mb).run_swebench_suite(
        suite_id=suite_id,
        tasks=tasks,
        agent=agent,
        predictions_path=args.output,
        dataset_name=args.dataset_name,
        limit=args.limit,
        append=args.append,
        redo_existing=args.redo_existing,
        skip_harness=args.skip_harness,
        harness_workers=args.harness_workers,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
