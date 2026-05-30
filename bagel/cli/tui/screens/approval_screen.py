from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import Screen
from textual.widgets import Button, Label, Static

from bagel.cli.chat.permissions import PermissionMode
from bagel.cli.tui.css import SCREEN_CSS


class ApprovalAction(Enum):
    """Actions available on approval items."""
    APPROVE = "approve"
    REJECT = "reject"


@dataclass
class PendingApproval:
    """Represents a pending approval item."""
    id: str
    title: str
    description: str
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)


class ApprovalScreen(Screen):
    """Permission-mode surface for approving how autonomous actions run."""

    CSS = SCREEN_CSS
    BINDINGS = [("escape", "app.pop_screen", "Back")]

    class ApprovalResolved(Message):
        """Posted when an approval is resolved (approved or rejected)."""
        def __init__(self, approval_id: str, action: ApprovalAction) -> None:
            self.approval_id = approval_id
            self.action = action
            super().__init__()

    def __init__(self) -> None:
        super().__init__()
        self._pending_approvals: list[PendingApproval] = []
        self._selected_index: int = 0

    def add_pending(self, item: PendingApproval) -> None:
        """Add a pending approval item to the queue."""
        self._pending_approvals.append(item)
        self._refresh_list()

    def remove_pending(self, approval_id: str) -> None:
        """Remove an approval item from the queue."""
        self._pending_approvals = [
            a for a in self._pending_approvals if a.id != approval_id
        ]
        if self._selected_index >= len(self._pending_approvals):
            self._selected_index = max(0, len(self._pending_approvals) - 1)
        self._refresh_list()

    def compose(self) -> ComposeResult:
        yield Vertical(
            Label("[bold orange3]Approval & Permission Mode[/bold orange3]", id="approval_title"),
            Static(f"Current mode: {PermissionMode.BUILD.value}", id="approval_current"),
            Button("Build", id="mode_build"),
            Button("Plan", id="mode_plan"),
            Button("Auto", id="mode_auto"),
            Button("Bypass", id="mode_bypass"),
            Vertical(id="pending_queue"),
            id="approval_screen",
        )

    def on_mount(self) -> None:
        self._refresh_list()

    def _refresh_list(self) -> None:
        """Refresh the pending queue display."""
        try:
            container = self.query_one("#pending_queue", Vertical)
        except Exception:
            return
        container.remove_children()
        if not self._pending_approvals:
            container.mount(Label("[dim]No pending approvals[/dim]", id="no_pending"))
        else:
            for i, item in enumerate(self._pending_approvals):
                is_selected = i == self._selected_index
                marker = "[cyan]>[1m[/]" if is_selected else "  "
                container.mount(
                    Horizontal(
                        Static(f"{marker} {item.title}", id=f"approval_title_{i}"),
                        Button("Approve", id=f"approve_{i}", variant="success"),
                        Button("Reject", id=f"reject_{i}", variant="error"),
                        id=f"approval_item_{i}",
                    )
                )

    def _resolve_approval(self, index: int, action: ApprovalAction) -> None:
        """Resolve a pending approval by index."""
        if 0 <= index < len(self._pending_approvals):
            item = self._pending_approvals[index]
            self.remove_pending(item.id)
            self.post_message(self.ApprovalResolved(item.id, action))
            self.app.notify(f"Approval {item.id}: {action.value}")

    def _switch_mode(self, mode_name: str) -> None:
        """Switch permission mode."""
        self.app.perm_manager.mode = PermissionMode(mode_name)
        self.query_one("#approval_current", Static).update(f"Current mode: {mode_name}")
        self.app.notify(f"Permission mode switched to {mode_name.upper()}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id.startswith("mode_"):
            self._switch_mode(button_id.removeprefix("mode_"))
        elif button_id.startswith("approve_"):
            try:
                index = int(button_id.removeprefix("approve_"))
                self._resolve_approval(index, ApprovalAction.APPROVE)
            except ValueError:
                pass
        elif button_id.startswith("reject_"):
            try:
                index = int(button_id.removeprefix("reject_"))
                self._resolve_approval(index, ApprovalAction.REJECT)
            except ValueError:
                pass
