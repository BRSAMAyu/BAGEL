from __future__ import annotations
import json
import sys
from pathlib import Path
import typer
from pydantic import BaseModel
from rich.console import Console
from rich.prompt import Prompt
from rich.table import Table

from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.config.loader import load_config, BagelConfig
from bagel.event_store.replay import replay_summary
from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.evaluation.runner import ExperimentRunner
from bagel.reporting.diagnostics import build_debug_checklist
from bagel.models.gateway import ChatMessage, ModelGateway
from bagel.models.prompts import prompt_registry_snapshot
from bagel.runtime import BagelRuntime
from bagel.schemas.task import AgentConfig, CodingTask

app = typer.Typer(help="BAGEL-Coder runtime", invoke_without_command=True)
config_app = typer.Typer(help="Manage BAGEL configurations")
db_app = typer.Typer(help="Manage BAGEL databases")
sandbox_app = typer.Typer(help="Sandbox diagnostics and management")
app.add_typer(config_app, name="config")
app.add_typer(db_app, name="db")
app.add_typer(sandbox_app, name="sandbox")


@app.callback()
def main(ctx: typer.Context) -> None:
    """Launch the chat UI by default when BAGEL is run from an interactive terminal."""
    if ctx.invoked_subcommand is not None:
        return
    if sys.stdin.isatty():
        from bagel.cli.chat.repl import REPLChatApp

        REPLChatApp().start()
        return
    typer.echo(ctx.get_help())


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


@app.command("experiment-readiness")
def experiment_readiness(
    root: Path = Path("."),
    require_live_llm: bool = typer.Option(False, "--require-live-llm", help="Fail readiness when MiniMax API key is missing."),
) -> None:
    from bagel.evaluation.readiness import check_experiment_readiness

    report = check_experiment_readiness(root, require_live_llm=require_live_llm)
    typer.echo(json.dumps(report.to_dict(), indent=2))
    if not report.passed:
        raise typer.Exit(code=1)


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
    continue_session: bool = typer.Option(False, "--continue", "-c", help="Continue the last session"),
    resume_session: bool = typer.Option(False, "--resume", "-r", help="Resume a session from the picker"),
    tui: bool = typer.Option(False, "--tui", help="Launch in interactive Textual TUI mode"),
) -> None:
    """Start the interactive BAGEL-Coder terminal chat REPL."""
    if tui:
        from bagel.cli.tui.app import BagelTUIApp
        tui_app = BagelTUIApp(model_name=model, mode=mode, continue_last=continue_session, resume_picker=resume_session)
        tui_app.run()
        return

    from bagel.cli.chat.repl import REPLChatApp
    repl_app = REPLChatApp(model_name=model, mode=mode)
    
    if continue_session:
        recent = repl_app.session_store.list_recent(limit=1)
        if recent:
            repl_app.session = recent[0]
            repl_app.console.print(f"[bold green]✓ Continuing last active session: {repl_app.session.session_id}[/bold green]")
        else:
            repl_app.console.print("[yellow]No recent session found. Starting new session.[/yellow]")
            
    elif resume_session:
        recent = repl_app.session_store.list_recent(limit=20)
        if not recent:
            repl_app.console.print("[yellow]No session history logs found to resume.[/yellow]")
        else:
            repl_app.console.print("\n[bold orange3]Select a session to resume:[/bold orange3]")
            for idx, s in enumerate(recent):
                repl_app.console.print(f"  [{idx}] {s.session_id} - {s.workspace_path} (${s.cost_usd:.3f})")
            ans = Prompt.ask("Choose index", choices=[str(i) for i in range(len(recent))], default="0")
            selected = recent[int(ans)]
            repl_app.session = selected
            repl_app.console.print(f"[bold green]✓ Successfully resumed session: {selected.session_id}[/bold green]")

    repl_app.start()


@app.command("bench")
def bench(
    config: Path = typer.Option(Path("configs/swebench_50.yaml"), "--config", help="Path to evaluation config manifest"),
    model_config: Path = typer.Option(Path("configs/bagel_full.yaml"), "--model-config", help="Path to BAGEL runtime/model config"),
    output: Path | None = typer.Option(None, "--output", help="Override manifest output path"),
    parallel: int = typer.Option(1, "--parallel", help="Number of parallel runners"),
    benchmark: str | None = typer.Option(None, "--benchmark", help="Built-in benchmark: realbench|swebench_multi|swebench_live|devbench|webarena"),
    split: str = typer.Option("full", "--split", help="Dataset split (swebench_live: full|lite|verified)"),
    limit: int | None = typer.Option(None, "--limit", help="Max tasks to run"),
    start_month: str | None = typer.Option(None, "--start-month", help="SWE-bench-Live start month (YYYY-MM)"),
    end_month: str | None = typer.Option(None, "--end-month", help="SWE-bench-Live end month (YYYY-MM)"),
    genesis_mode: bool = typer.Option(False, "--genesis", help="Run via Genesis pipeline (RealBench/DevBench)"),
) -> None:
    """Run a benchmark manifest with the same ExperimentRunner used by reports."""
    console = Console()

    if benchmark:
        builtin_path = Path("configs/benchmarks") / f"{benchmark}.yaml"
        if builtin_path.exists():
            config = builtin_path
        else:
            raise typer.BadParameter(f"unknown built-in benchmark: {benchmark}. Expected: realbench, swebench_multi, swebench_live, devbench, webarena")

    if not config.exists():
        raise typer.BadParameter(f"benchmark config not found: {config}")
    if parallel != 1:
        console.print("[yellow]Parallel execution is reserved for a future runner. Running sequentially for deterministic traces.[/yellow]")

    tasks, agents, manifest_output = load_benchmark_suite(config)

    if genesis_mode and tasks:
        from bagel.genesis.benchmarks import BENCHMARK_GENESIS_BRIDGES
        for t in tasks:
            bridge = BENCHMARK_GENESIS_BRIDGES.get(t.benchmark_source)
            if bridge:
                console.print(f"[cyan]Genesis bridge:[/cyan] {t.benchmark_source} → {t.task_id}")

    output_path = output or manifest_output
    if not tasks:
        raise typer.BadParameter(f"benchmark manifest has no tasks: {config}")
    if not agents:
        raise typer.BadParameter(f"benchmark manifest has no agents: {config}")

    if limit:
        tasks = tasks[:limit]

    cfg = load_config(model_config if model_config.exists() else None)
    report = ExperimentRunner(cfg).run_suite(tasks, agents, output_path)

    table = Table(title=f"Benchmark Suite Completed: {config.name}")
    table.add_column("Agent", style="cyan")
    table.add_column("Runs", justify="right")
    table.add_column("Success", justify="right", style="green")
    table.add_column("Rate", justify="right")
    table.add_column("Output", style="magenta")
    by_agent: dict[str, dict[str, int]] = {}
    for result in report.results:
        kind = str(result.metrics.get("baseline_kind") or "bagel_full")
        bucket = by_agent.setdefault(kind, {"runs": 0, "success": 0})
        bucket["runs"] += 1
        bucket["success"] += int(result.success)
    for kind, values in sorted(by_agent.items()):
        runs = values["runs"]
        success = values["success"]
        rate = success / runs if runs else 0.0
        table.add_row(kind, str(runs), str(success), f"{rate:.1%}", str(output_path))
    console.print(table)


@app.command("create")
def create_mission(
    mission_type: str = typer.Option(..., "--mission", help="Mission type: genesis or sentinel"),
    vision: Path | None = typer.Option(None, "--vision", help="Path to vision YAML/JSON file"),
    name: str | None = typer.Option(None, "--name", help="Mission name (auto-generated if not provided)"),
    output_dir: Path = typer.Option(Path("."), "--output", help="Output directory for the mission"),
    config: Path = Path("configs/bagel_full.yaml"),
) -> None:
    """Start a new Genesis long-running mission (genesis or sentinel)."""
    from bagel.genesis.mission import GenesisMission, SentinelMission
    from bagel.genesis.mpd import MasterProgressDocument
    from bagel.genesis.constitution import VisionConstitution, load_constitution
    from bagel.genesis.runtime import GenesisRuntime
    from bagel.config.loader import load_config

    if mission_type not in ("genesis", "sentinel"):
        raise typer.BadParameter("mission_type must be 'genesis' or 'sentinel'")

    # Load constitution if provided
    constitution: VisionConstitution | None = None
    if vision:
        if not vision.exists():
            raise typer.BadParameter(f"Vision file not found: {vision}")
        constitution = load_constitution(vision)
        errors = constitution.validate()
        if errors:
            raise typer.BadParameter(f"Constitution validation failed: {', '.join(errors)}")

    # Create mission
    if mission_type == "genesis":
        mission = GenesisMission()
    else:
        mission = SentinelMission()

    # Initialize MPD
    mpd = MasterProgressDocument()
    mpd.mission_type = mission_type
    mpd.vision = constitution.north_star.get("one_sentence", "N/A") if constitution else "Sentinel mission"
    mpd.product_name = name or "unnamed"
    mpd.save(output_dir / ".bagel" / "progress.md")

    # Load runtime config
    cfg = load_config(config if config.exists() else None)
    runtime = GenesisRuntime(cfg)

    console = Console()
    console.print(f"[bold orange3]Starting BAGEL Genesis Mission:[/bold orange3] {mission_type}")
    console.print(f"[cyan]Output directory:[/cyan] {output_dir}")
    console.print(f"[cyan]Phases:[/cyan] {len(mission.get_phases())}")
    console.print("")
    console.print("[yellow]To run the mission interactively, use: bagel chat[/yellow]")
    console.print("[dim]Genesis will load progress from .bagel/progress.md on context compaction.[/dim]")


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


# ------------------------------------------------------------------
# Config App Commands Group
# ------------------------------------------------------------------

@config_app.command("init")
def config_init() -> None:
    """Run interactive configuration wizard."""
    from bagel.cli.config.wizard import run_config_wizard
    run_config_wizard()


@config_app.command("set")
def config_set(key: str, value: str, scope: str = "global") -> None:
    """Set a configuration key (e.g. models.executor.model minimax)."""
    from bagel.cli.config.settings import ConfigSubsystem
    sub = ConfigSubsystem()
    sub.set_key(key, value, scope)
    typer.echo(f"✓ Set {key} = {value} in {scope} configuration.")


@config_app.command("get")
def config_get(key: str) -> None:
    """Get a configuration key value."""
    from bagel.cli.config.settings import ConfigSubsystem
    sub = ConfigSubsystem()
    value = sub.get_key(key)
    typer.echo(f"{key}: {value}")


@config_app.command("list")
def config_list() -> None:
    """List all active configuration layers merged."""
    from bagel.cli.config.settings import ConfigSubsystem
    import yaml
    sub = ConfigSubsystem()
    merged = sub.load_merged_dict()
    typer.echo(yaml.safe_dump(merged, sort_keys=True))


@config_app.command("path")
def config_path(scope: str = "global") -> None:
    """Show the path to the configuration file."""
    from bagel.cli.config.settings import ConfigSubsystem
    sub = ConfigSubsystem()
    typer.echo(str(sub.get_config_path(scope)))


# ------------------------------------------------------------------
# DB App Commands Group
# ------------------------------------------------------------------

@db_app.command("vacuum")
def db_vacuum(
    path: Path = typer.Argument(Path("runs"), help="Path to events sqlite database file or a directory containing sqlite databases")
) -> None:
    """Vacuum SQLite event databases to reclaim unused disk space.

    Runs PRAGMA wal_checkpoint(TRUNCATE), PRAGMA optimize, and VACUUM for full
    WAL-mode maintenance: sync WAL to main file, update statistics, compact DB.
    """
    files = []
    if path.is_file():
        files.append(path)
    elif path.is_dir():
        files.extend(path.glob("**/*.sqlite"))
    else:
        typer.echo(f"Error: Path {path} does not exist.")
        raise typer.Exit(1)

    if not files:
        typer.echo("No SQLite database files found.")
        return

    for db_file in files:
        try:
            store = SQLiteEventStore(db_file)
            store.vacuum()
            store.close()
            typer.echo(f"✓ Vacuumed database: {db_file}")
        except Exception as e:
            typer.echo(f"✗ Failed to vacuum {db_file}: {e}")


@sandbox_app.command("doctor")
def sandbox_doctor() -> None:
    """Check sandbox capabilities and output a platform capability matrix."""
    from bagel.sandbox.doctor import check_platform, run_diagnostics, format_report
    platform_info = check_platform()
    capabilities = run_diagnostics()
    report = format_report(platform_info, capabilities)
    typer.echo(report)


if __name__ == "__main__":
    app()


