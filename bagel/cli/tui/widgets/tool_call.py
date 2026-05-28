from __future__ import annotations
from textual.widget import Widget
from textual.widgets import Static
from textual.app import ComposeResult
from rich.panel import Panel
from rich.text import Text


class ToolCallWidget(Widget):
    """Interactive Collapsible Panel displaying tool execution details and outcomes."""

    def __init__(self, tool_name: str, args: dict, success: bool, output: str, error: str | None = None) -> None:
        super().__init__()
        self.tool_name = tool_name
        self.args = args
        self.success = success
        self.output = output
        self.error = error

    def compose(self) -> ComposeResult:
        border_style = "green" if self.success else "red"
        status_text = "✓ SUCCESS" if self.success else "✗ FAILED"
        
        content = [
            f"[bold cyan]Tool:[/bold cyan] {self.tool_name}",
            f"[bold cyan]Arguments:[/bold cyan] {self.args}",
            f"[bold cyan]Status:[/bold cyan] [{border_style}]{status_text}[/{border_style}]",
        ]
        
        if self.success:
            # truncate output if long
            snippet = self.output
            if len(snippet) > 200:
                snippet = snippet[:200] + "\n... [Output Truncated]"
            content.append(f"[bold green]Output:[/bold green]\n{snippet}")
        else:
            content.append(f"[bold red]Error:[/bold red] {self.error or 'Unknown ACI error'}")
            
        panel = Panel(
            "\n".join(content),
            title="ACI Tool Execution Log",
            border_style=border_style,
            padding=(1, 2)
        )
        yield Static(panel)
