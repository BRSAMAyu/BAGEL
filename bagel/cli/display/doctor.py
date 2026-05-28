from __future__ import annotations

import os
import sys
import subprocess
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.table import Table


def run_diagnostics() -> int:
    console = Console()
    console.print("\n[bold orange3]BAGEL-Coder Environment Diagnostics[/bold orange3]")
    console.print("=" * 45)

    table = Table(show_header=False, box=None)
    table.add_column("Key", style="bold cyan")
    table.add_column("Status")

    warnings = 0

    # 1. System toolchains
    python_ver = sys.version.split()[0]
    table.add_row("Python version", f"✓ {python_ver}")

    try:
        git_res = subprocess.run(["git", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        git_ver = git_res.stdout.strip()
        table.add_row("Git version", f"✓ {git_ver}")
    except Exception:
        table.add_row("Git version", "✗ Git is not installed or not in PATH")
        warnings += 1

    # 2. Env keys
    openai_key = os.environ.get("OPENAI_API_KEY")
    glm_key = os.environ.get("GLM_API_KEY")

    if openai_key:
        table.add_row("OPENAI_API_KEY", f"✓ Set (ends in ...{openai_key[-4:]})")
    else:
        table.add_row("OPENAI_API_KEY", "✗ Missing (required for MiniMax)")
        warnings += 1

    if glm_key:
        table.add_row("GLM_API_KEY", f"✓ Set (ends in ...{glm_key[-4:]})")
    else:
        table.add_row("GLM_API_KEY", "⚠ Missing (optional, required for GLM-5.1)")
        warnings += 1

    # 3. Workspace
    cwd = Path.cwd()
    table.add_row("Active Workspace", str(cwd))

    is_git = (cwd / ".git").exists()
    if is_git:
        table.add_row("Git workspace", "✓ Yes")
    else:
        table.add_row("Git workspace", "⚠ No (.git folder not detected in current directory)")
        warnings += 1

    console.print(table)
    console.print("-" * 45)

    if warnings == 0:
        console.print("[bold green]All environmental sanity checks passed successfully![/bold green]\n")
        return 0
    else:
        console.print(f"[bold yellow]Completed checks with {warnings} warnings/errors. Check your configs.[/bold yellow]\n")
        return 1
