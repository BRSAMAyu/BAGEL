from __future__ import annotations
from textual.widgets import Static
from rich.panel import Panel
from rich.text import Text


class DiffView(Static):
    """Renders active workspace git diff patches with custom highlighted line colors."""

    def update_diff(self, diff_text: str) -> None:
        """Parse unified diff text and format with beautiful colors."""
        if not diff_text or diff_text.strip() == "":
            self.update(Panel("No active changes in workspace.", title="Git Diff View", border_style="dim"))
            return

        rich_text = Text()
        for line in diff_text.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                rich_text.append(line + "\n", style="green")
            elif line.startswith("-") and not line.startswith("---"):
                rich_text.append(line + "\n", style="red")
            elif line.startswith("@@"):
                rich_text.append(line + "\n", style="cyan")
            elif line.startswith("diff") or line.startswith("index") or line.startswith("---") or line.startswith("+++"):
                rich_text.append(line + "\n", style="bold yellow")
            else:
                rich_text.append(line + "\n", style="dim")

        self.update(Panel(rich_text, title="Git Diff View", border_style="yellow"))
