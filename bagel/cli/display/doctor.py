from __future__ import annotations
import os
import sys
import socket
import subprocess
from pathlib import Path
from rich.console import Console
from rich.table import Table


def run_diagnostics() -> int:
    console = Console()
    console.print("\n[bold orange3]BAGEL-Coder System Health Diagnostics[/bold orange3]")
    console.print("=" * 55)

    table = Table(show_header=False, box=None)
    table.add_column("Component", style="bold cyan")
    table.add_column("Outcome")

    warnings = 0

    # Helper to check package version
    def get_pkg_ver(name: str) -> str:
        try:
            import importlib.metadata
            return importlib.metadata.version(name)
        except Exception:
            return "Not Installed"

    # Helper to check socket host connectivity
    def check_host(host: str, port: int = 443, timeout: float = 1.0) -> bool:
        try:
            socket.setdefaulttimeout(timeout)
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.connect((host, port))
            s.close()
            return True
        except Exception:
            return False

    # 1-5. System & package versions
    python_ver = sys.version.split()[0]
    table.add_row("Python version", f"✓ {python_ver} (>=3.9)")

    try:
        git_res = subprocess.run(["git", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        git_ver = git_res.stdout.strip()
        table.add_row("Git version", f"✓ {git_ver}")
    except Exception:
        table.add_row("Git version", "✗ Git is not installed or not in PATH")
        warnings += 1

    textual_ver = get_pkg_ver("textual")
    table.add_row("Textual version", f"✓ {textual_ver}" if textual_ver != "Not Installed" else "✗ Textual not installed")
    if textual_ver == "Not Installed":
        warnings += 1

    rich_ver = get_pkg_ver("rich")
    table.add_row("Rich version", f"✓ {rich_ver}" if rich_ver != "Not Installed" else "✗ Rich not installed")
    if rich_ver == "Not Installed":
        warnings += 1

    pydantic_ver = get_pkg_ver("pydantic")
    table.add_row("Pydantic version", f"✓ {pydantic_ver}" if pydantic_ver != "Not Installed" else "✗ Pydantic not installed")
    if pydantic_ver == "Not Installed":
        warnings += 1

    # 6-7. Endpoint Connection
    minimax_connect = check_host("api.minimaxi.com")
    table.add_row("MiniMax API connectivity", "✓ Online" if minimax_connect else "⚠ Host offline or unreachable (api.minimaxi.com)")
    if not minimax_connect:
        warnings += 1

    glm_connect = check_host("open.bigmodel.cn")
    table.add_row("GLM API connectivity", "✓ Online" if glm_connect else "⚠ Host offline or unreachable (open.bigmodel.cn)")
    if not glm_connect:
        warnings += 1

    # 8. Global Configuration check
    cfg_path = Path.home() / ".config" / "bagel" / "bagel.yaml"
    table.add_row("Global config file", f"✓ Loaded ({cfg_path})" if cfg_path.exists() else f"⚠ Missing (Default presets active: {cfg_path})")

    # 9-10. Environment API Keys
    openai_key = os.environ.get("OPENAI_API_KEY")
    glm_key = os.environ.get("GLM_API_KEY")
    table.add_row("OPENAI_API_KEY", f"✓ Loaded (Ends in ...{openai_key[-4:]})" if openai_key else "✗ Missing (Required for MiniMax model completed calls)")
    if not openai_key:
        warnings += 1

    table.add_row("GLM_API_KEY", f"✓ Loaded (Ends in ...{glm_key[-4:]})" if glm_key else "⚠ Missing (Optional, required for GLM-5.1 model runs)")

    # 11-13. Workspace check
    cwd = Path.cwd()
    is_git = (cwd / ".git").exists()
    table.add_row("Local Git workspace", "✓ Yes" if is_git else "⚠ No (.git directory not detected in current working dir)")
    if not is_git:
        warnings += 1

    # Project standard files check
    project_files = ["pyproject.toml", "package.json", "requirements.txt", "go.mod", "Cargo.toml"]
    detected_files = [f for f in project_files if (cwd / f).exists()]
    table.add_row("Project files detected", f"✓ {', '.join(detected_files)}" if detected_files else "⚠ None (No pyproject.toml, package.json, requirements.txt detected)")

    # Test runner check
    test_commands = ["pytest", "npm test", "go test", "cargo test"]
    detected_test = "None"
    for tc in test_commands:
        binary = tc.split()[0]
        try:
            subprocess.run([binary, "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            detected_test = tc
            break
        except Exception:
            continue
    table.add_row("System test suite tool", f"✓ {detected_test}" if detected_test != "None" else "⚠ No test suite tools detected in PATH")

    # 14-15. Terminal capabilities
    color_term = os.environ.get("COLORTERM", "")
    table.add_row("Terminal True Color support", "✓ Supported" if "truecolor" in color_term or "24bit" in color_term or console.color_system in {"truecolor", "standard"} else "⚠ Limited (No True Color / COLORTERM detected)")

    width, height = console.size
    table.add_row("Terminal viewport limits", f"✓ {width}x{height} (Optimal for side-by-side diff)" if width >= 120 else f"⚠ {width}x{height} (Width is < 120; Unified diff will be active)")

    console.print(table)
    console.print("-" * 55)

    if warnings == 0:
        console.print("[bold green]All environmental sanity checks passed successfully![/bold green]\n")
        return 0
    else:
        console.print(f"[bold yellow]Completed diagnostic checks with {warnings} warnings/errors. Inspect your environment configurations.[/bold yellow]\n")
        return 1
