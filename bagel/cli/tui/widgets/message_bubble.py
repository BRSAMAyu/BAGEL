from __future__ import annotations
from textual.widget import Widget
from textual.widgets import Static
from textual.app import ComposeResult
from rich.panel import Panel
from rich.markdown import Markdown


class MessageBubble(Widget):
    """A beautiful message bubble rendering Markdown content for interactive chat dialogues."""

    def __init__(self, sender: str, content: str, id: str | None = None) -> None:
        super().__init__(id=id)
        self.sender = sender.lower()
        self.content = content

    def compose(self) -> ComposeResult:
        md = Markdown(self.content)
        title = "User" if self.sender == "user" else "BAGEL-Coder"
        border_style = "cyan" if self.sender == "user" else "orange3"
        panel = Panel(
            md,
            title=f"[bold]{title}[/bold]",
            title_align="left",
            border_style=border_style,
            padding=(1, 2),
        )
        yield Static(panel)
