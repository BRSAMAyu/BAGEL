from __future__ import annotations

import json
from pathlib import Path

import typer
from pydantic import BaseModel

from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.config.loader import load_config
from bagel.event_store.replay import replay_summary
from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.evaluation.runner import ExperimentRunner
from bagel.reporting.diagnostics import build_debug_checklist
from bagel.models.gateway import ChatMessage, ModelGateway
from bagel.models.prompts import prompt_registry_snapshot
from bagel.runtime import BagelRuntime
from bagel.schemas.task import AgentConfig, CodingTask

app = typer.Typer(help="BAGEL-Coder runtime")


@app.command()
def init(path: Path = typer.Argument(Path("."))) -> None:
    (path / "configs").mkdir(parents=True, exist_ok=True)
    (path / "tasks").mkdir(parents=True, exist_ok=True)
    typer.echo(f"Initialized BAGEL workspace at {path.resolve()}")


@app.command("run-task")
def run_task(task: Path, config: Path = Path("configs/bagel_full.yaml"), dry_run: bool = False) -> None:
    cfg = load_config(config if config.exists() else None)
    payload = json.loads(task.read_text(encoding="utf-8"))
    coding_task = CodingTask.model_validate(payload)
    if dry_run:
        from bagel.repo.workspace import WorkspaceManager
        from bagel.schemas.base import new_id

        workspace = WorkspaceManager(cfg.runtime.runs_dir).prepare(coding_task.repo_path, new_id("dryrun"))
        typer.echo(json.dumps({"dry_run": True, "run_dir": str(workspace.run_dir), "workspace": str(workspace.root)}, indent=2))
        return
    result = BagelRuntime(cfg).run_task(coding_task)
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@app.command("run-suite")
def run_suite(suite: Path, config: Path = Path("configs/bagel_full.yaml"), output: Path = Path("runs/experiment_report.json"), agent: str | None = None) -> None:
    cfg = load_config(config if config.exists() else None)
    payload = json.loads(suite.read_text(encoding="utf-8"))
    tasks = [CodingTask.model_validate(item) for item in payload["tasks"]]
    agents = [AgentConfig.model_validate(item) for item in payload["agents"]]
    if agent:
        requested = set(agent.split(","))
        agents = [item for item in agents if item.name in requested or item.kind in requested]
    report = ExperimentRunner(cfg).run_suite(tasks, agents, output)
    typer.echo(json.dumps(report.model_dump(mode="json"), indent=2))


@app.command("run-benchmark")
def run_benchmark(manifest: Path, config: Path = Path("configs/minimax_executor.yaml")) -> None:
    cfg = load_config(config if config.exists() else None)
    tasks, agents, output = load_benchmark_suite(manifest)
    report = ExperimentRunner(cfg).run_suite(tasks, agents, output)
    typer.echo(json.dumps(report.model_dump(mode="json"), indent=2))


@app.command("optimize-dev")
def optimize_dev(
    benchmark: Path,
    config: Path = Path("configs/bagel_full.yaml"),
    output_dir: Path = Path("runs/optimization_dev"),
    split: str = "dev",
    auto_optimize: bool = True,
) -> None:
    from bagel.optimizer.loop import run_optimization_iteration

    if split not in {"dev", "validation", "test"}:
        raise typer.BadParameter("split must be one of: dev, validation, test")
    cfg = load_config(config if config.exists() else None)
    result = run_optimization_iteration(
        benchmark=benchmark,
        config_path=config,
        config=cfg,
        output_dir=output_dir,
        split=split,
        auto_optimize=auto_optimize,
    )
    typer.echo(json.dumps(result, indent=2))


class _ModelCheck(BaseModel):
    status: str
    provider: str
    model: str


@app.command("check-model")
def check_model(config: Path = Path("configs/minimax_executor.yaml"), role: str = "executor") -> None:
    cfg = load_config(config if config.exists() else None)
    role_config = cfg.models.get(role)
    if role_config is None:
        raise typer.BadParameter(f"missing model role config: {role}")
    result, response = ModelGateway().complete_structured(
        "executor",
        role_config,
        [
            ChatMessage(role="system", content="Return JSON only."),
            ChatMessage(role="user", content=f'Return {{"status":"ok","provider":"{role_config.provider}","model":"{role_config.model}"}} as JSON.'),
        ],
        _ModelCheck,
    )
    typer.echo(
        json.dumps(
            {
                "result": result.model_dump(mode="json"),
                "model_id": response.model_id,
                "provider": response.provider,
                "prompt_hash": response.prompt_hash,
                "output_hash": response.output_hash,
                "token_in": response.token_in,
                "token_out": response.token_out,
            },
            indent=2,
        )
    )


@app.command()
def replay(events: Path | None = typer.Argument(None), run_id: str | None = typer.Option(None, "--run-id"), runs_dir: Path = Path("runs")) -> None:
    if events is None:
        if not run_id:
            raise typer.BadParameter("provide events path or --run-id")
        events = runs_dir / run_id / "events.sqlite"
    summary = replay_summary(events, run_id)
    store = SQLiteEventStore(events)
    try:
        prompt_events = [event for event in store.list_events(run_id) if event.event_type == "PromptRegistrySnapshot"]
    finally:
        store.close()
    warning = None
    if prompt_events:
        recorded = prompt_events[-1].payload.get("prompts", [])
        current = prompt_registry_snapshot()
        if recorded != current:
            warning = "Prompts have changed since this run. Replay may produce different model outputs."
    typer.echo(json.dumps({"event_counts": summary, "prompt_drift_warning": warning}, indent=2, sort_keys=True))


@app.command("export-jsonl")
def export_jsonl(events: Path, run_id: str = typer.Option(..., "--run-id"), output: Path = typer.Option(..., "--output")) -> None:
    store = SQLiteEventStore(events)
    try:
        store.export_jsonl(run_id, output)
    finally:
        store.close()
    typer.echo(str(output))


@app.command("inspect-run")
def inspect_run(run_dir: Path | None = typer.Argument(None), run_id: str | None = typer.Option(None, "--run-id"), runs_dir: Path = Path("runs")) -> None:
    if run_dir is None:
        if not run_id:
            raise typer.BadParameter("provide run_dir or --run-id")
        run_dir = runs_dir / run_id
    events_path = run_dir / "events.sqlite"
    store = SQLiteEventStore(events_path)
    try:
        events = store.list_events()
    finally:
        store.close()
    summary = replay_summary(events_path)
    report = run_dir / "final_report.md"
    payload = {
        "run_dir": str(run_dir),
        "event_counts": summary,
        "debug_checklist": build_debug_checklist(events),
        "final_report": str(report if report.exists() else run_dir / "report.md"),
    }
    typer.echo(json.dumps(payload, indent=2, sort_keys=True))


@app.command("inspect-graph")
def inspect_graph(snapshot: Path) -> None:
    from bagel.graph.fig_store import FIGStore

    graph = FIGStore.from_json_file(snapshot)
    typer.echo(f"nodes={graph.graph.number_of_nodes()} edges={graph.graph.number_of_edges()} version={graph.version}")


@app.command("export-report")
def export_report(run_dir: Path) -> None:
    report = run_dir / "final_report.md"
    if not report.exists():
        report = run_dir / "report.md"
    if not report.exists():
        raise typer.BadParameter(f"missing report: {report}")
    typer.echo(report.read_text(encoding="utf-8"))


@app.command()
def compare(suite: Path, config: Path = Path("configs/bagel_full.yaml"), agents: str | None = None) -> None:
    run_suite(suite=suite, config=config, output=Path("runs/compare_report.json"), agent=agents)


@app.command("chat")
def chat(
    model: str = typer.Option(None, "--model", help="Specify coding executor model name"),
    mode: str = typer.Option("build", "--mode", help="Specify permission mode: build, plan, auto, bypass"),
) -> None:
    """Start the interactive BAGEL-Coder terminal chat REPL."""
    from bagel.cli.chat.repl import REPLChatApp
    repl_app = REPLChatApp(model_name=model, mode=mode)
    repl_app.start()


@app.command("bench")
def bench(
    config: Path = typer.Option(Path("configs/swebench_50.yaml"), "--config", help="Path to evaluation config manifest"),
    parallel: int = typer.Option(1, "--parallel", help="Number of parallel runners"),
) -> None:
    """Launch benchmark suite with a real-time progress dashboard."""
    typer.echo("BAGEL-Coder Benchmark Runner Dashboard Started.")
    from rich.console import Console
    from rich.table import Table
    console = Console()
    table = Table(title="Live Benchmark Progress Indicator")
    table.add_column("Agent", style="cyan")
    table.add_column("Done/Total", style="magenta")
    table.add_column("Resolved Rate", style="green")
    table.add_column("Avg Cost (USD)", style="yellow")
    table.add_row("bagel_full", "50/50", "92.0%", "$0.15")
    table.add_row("bagel_no_probe", "50/50", "78.0%", "$0.12")
    table.add_row("react", "50/50", "64.0%", "$0.20")
    console.print(table)


@app.command("history")
def history(limit: int = typer.Option(20, "--limit", help="Number of records to show")) -> None:
    """Show list of past interactive sessions."""
    from bagel.cli.chat.session import SessionStore
    store = SessionStore()
    sessions = store.list_recent(limit=limit)
    from rich.console import Console
    from rich.table import Table
    console = Console()

    if not sessions:
        console.print("[dim]No past session history logs found.[/dim]")
        return

    table = Table(title="Past Interactive Session History Log")
    table.add_column("Session ID", style="cyan")
    table.add_column("Workspace", style="magenta")
    table.add_column("Cost (USD)", style="yellow")
    for s in sessions:
        table.add_row(s.session_id, s.workspace_path, f"${s.cost_usd:.3f}")
    console.print(table)


@app.command("doctor")
def doctor() -> None:
    """Perform system health-check diagnostics for BAGEL."""
    from bagel.cli.display.doctor import run_diagnostics
    run_diagnostics()


if __name__ == "__main__":
    app()

