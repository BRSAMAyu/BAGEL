from __future__ import annotations
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt, Confirm
from bagel.cli.config.settings import ConfigSubsystem


def run_config_wizard() -> None:
    console = Console()
    console.print("\n[bold orange3]Welcome to the BAGEL-Coder Configuration Wizard![/bold orange3]")
    console.print("This wizard will help you initialize your global configurations.")
    console.print("=" * 60)

    cfg_sub = ConfigSubsystem()

    # 1. Model Provider choice
    provider = Prompt.ask(
        "Choose default Model Provider",
        choices=["minimax", "glm", "none"],
        default="minimax"
    )

    # 2. Model Name
    default_model = "MiniMax-M2.7" if provider == "minimax" else ("glm-5.1" if provider == "glm" else "none")
    model_name = Prompt.ask(
        "Enter Model Name",
        default=default_model
    )

    # 3. Enabled check
    enabled = Confirm.ask("Enable this model by default?", default=True)

    # 4. Temperature
    temp = Prompt.ask("Enter default temperature (0.0 to 1.0)", default="0.3")

    # 5. Max Iterations
    iterations = Prompt.ask("Enter maximum repair iterations", default="15")

    # Write configs
    cfg_sub.set_key("models.executor.provider", provider, "global")
    cfg_sub.set_key("models.executor.model", model_name, "global")
    cfg_sub.set_key("models.executor.enabled", enabled, "global")
    cfg_sub.set_key("models.executor.temperature", float(temp), "global")
    cfg_sub.set_key("runtime.max_iterations", int(iterations), "global")

    console.print("\n[bold green]✓ Configurations successfully initialized and saved![/bold green]")
    console.print(f"Global configuration file is stored at: [cyan]{cfg_sub.global_config_path}[/cyan]\n")
