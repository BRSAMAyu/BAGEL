from __future__ import annotations
from textual.containers import VerticalScroll
from textual.app import ComposeResult
from bagel.cli.tui.widgets.message_bubble import MessageBubble


class MessageList(VerticalScroll):
    """Scrollable container that holds and updates all chat message bubbles."""

    def add_message(self, sender: str, content: str) -> None:
        """Dynamically append a new message bubble and scroll to the bottom."""
        bubble = MessageBubble(sender, content)
        self.mount(bubble)
        self.call_after_refresh(self.scroll_end)

    def clear_messages(self) -> None:
        """Clear all messages in the list."""
        for child in list(self.children):
            child.remove()
