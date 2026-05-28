from __future__ import annotations

from typing import Any
from rich.console import Console, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.box import ROUNDED, DOUBLE
from rich.syntax import Syntax


class BeliefCardRenderer:
    """Renders stunning, colorized status cards for BAGEL active beliefs."""

    STATE_COLORS = {
        "nominal": "cyan",
        "challenged": "yellow",
        "attributed": "blue",
        "survived": "green",
        "revised": "magenta",
        "falsified": "red",
        "stale": "bright_black",
        "retired": "red dim",
    }

    def render(self, belief: dict[str, Any]) -> Panel:
        bid = belief.get("belief_id", "Unknown")
        state = belief.get("lifecycle_state", "nominal")
        claim = belief.get("claim", "(No claim text)")
        btype = belief.get("belief_type", "other")
        risk = belief.get("risk_level", "medium")
        falsify = belief.get("falsification_condition", "None")

        color = self.STATE_COLORS.get(state, "white")
        
        text = Text()
        text.append(f'"{claim}"\n\n', style="italic white")
        text.append("Type: ", style="bold")
        text.append(f"{btype}  ", style="magenta")
        text.append("Risk: ", style="bold")
        text.append(f"{risk}\n", style="yellow")
        text.append("Falsification: ", style="bold")
        text.append(f"{falsify}", style="red dim")

        title = Text.assemble(
            (f" BELIEF: {bid} ", f"bold {color}"),
            (f" ● {state.upper()} ", f"bold reverse {color}")
        )

        return Panel(
            text,
            title=title,
            border_style=color,
            box=ROUNDED,
            padding=(1, 2),
            width=80,
        )


class EvidenceTableRenderer:
    """Renders highly legible, live evidence matrices."""

    def render(self, matrix: dict[str, Any]) -> Panel:
        table = Table(box=ROUNDED, show_header=True, header_style="bold magenta")
        table.add_column("Belief ID", style="cyan", width=15)
        table.add_column("Contradiction", style="red", justify="center")
        table.add_column("Survival", style="green", justify="center")
        table.add_column("Net Weight", style="yellow", justify="center")
        table.add_column("Attribution Status", style="bold white", justify="center")

        cells = matrix.get("cells", {})
        entropy = matrix.get("entropy", 0.0)
        decision = matrix.get("decision", "SURVIVE")

        for bid, cell in cells.items():
            contra = cell.get("contradiction", 0.0)
            surv = cell.get("survival", 0.0)
            net = cell.get("net", contra - surv)
            status = cell.get("status", "NOMINAL")

            # progress bars
            contra_bar = "■" * int(contra * 10) + "□" * (10 - int(contra * 10))
            surv_bar = "■" * int(surv * 10) + "□" * (10 - int(surv * 10))

            table.add_row(
                bid,
                f"{contra_bar} ({contra:.1f})",
                f"{surv_bar} ({surv:.1f})",
                f"{net:.1f}",
                status
            )

        footer = Text()
        footer.append(f"\nDecoupled Empirical Entropy: {entropy:.3f}\n", style="bold blue")
        footer.append(f"Arbiter Decision Directive: ", style="bold")
        footer.append(f"{decision}\n", style="bold reverse red" if "REVISE" in decision else "bold reverse green")

        # Combine table and footer
        from rich.console import Group
        group = Group(table, footer)

        return Panel(
            group,
            title="[bold yellow] Live Evidence Matrix [/bold yellow]",
            border_style="yellow",
            box=DOUBLE,
            width=85,
        )


class AttributionFlowRenderer:
    """Visualizes how feedbacks invalidate beliefs and supported actions."""

    def render(self, flow: dict[str, Any]) -> Panel:
        fb = flow.get("feedback", "IndexError")
        belief = flow.get("belief", "BELIEF_001")
        action = flow.get("action", "ACTION_001")
        status = flow.get("status", "REVISE")

        text = Text()
        text.append("\n  FEEDBACK ", style="bold red")
        text.append(f"({fb}) ", style="red")
        text.append("───[falsifies]───> ", style="dim")
        text.append(f" {belief} \n", style="bold cyan")
        
        text.append("        │                                 │\n", style="dim")
        text.append("        │ (trigger probe)                 │ (supports)\n", style="dim")
        text.append("        ▼                                 ▼\n", style="dim")
        
        text.append("    PROBE_001 (confirmed)             ", style="bold green")
        text.append(f"{action} (code_edit)\n", style="bold magenta")
        
        text.append(f"\n  Arbiter Core Resolution Flow: {status} ACTION\n", style="bold reverse blue")

        return Panel(
            text,
            title="[bold green] Attribution Causal Flow [/bold green]",
            border_style="green",
            box=ROUNDED,
            width=80,
        )


class DiffViewRenderer:
    """Pretty prints Git diff blocks side-by-side or stacked using Rich Syntax."""

    def render(self, diff_text: str) -> Panel:
        if not diff_text.strip():
            return Panel("No differences identified in workspace.", title="Diff Preview", border_style="dim")

        # Color lines manually or using Syntax with custom diff lexer
        syntax = Syntax(diff_text, "diff", theme="monokai", word_wrap=True)
        return Panel(
            syntax,
            title="[bold magenta] Workspace Diff Preview [/bold magenta]",
            border_style="magenta",
            box=ROUNDED,
            width=85,
        )
