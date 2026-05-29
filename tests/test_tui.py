from __future__ import annotations

import pytest
pytest.importorskip("textual")

from pathlib import Path
from bagel.cli.tui.app import BagelTUIApp, HelpScreen
from bagel.cli.tui.screens.chat_screen import ChatScreen
from bagel.cli.tui.screens.session_screen import SessionScreen
from bagel.cli.tui.widgets.message_bubble import MessageBubble
from bagel.cli.tui.widgets.message_list import MessageList
from bagel.cli.tui.widgets.tool_call import ToolCallWidget
from bagel.cli.tui.widgets.diff_view import DiffView
from bagel.cli.tui.widgets.belief_card import BeliefCard
from bagel.cli.tui.widgets.evidence_table import EvidenceTable
from bagel.cli.tui.widgets.status_bar import TUIStatusBar
from bagel.cli.chat.session import SessionStore


def test_tui_app_instantiation(tmp_path):
    app = BagelTUIApp(model_name="gpt-4o", mode="plan")
    assert app.perm_manager.mode.value == "plan"
    # Session is created in on_mount (after Textual screen push) to avoid
    # a Textual CSS layout issue with pydantic model attributes on the app.
    # Check that the deferred creation path is wired correctly.
    assert app.session is None  # not yet created (no run_test / on_mount)


def test_tui_widgets_and_screens():
    bubble = MessageBubble(sender="user", content="Hello test prompt")
    assert bubble.sender == "user"
    assert bubble.content == "Hello test prompt"

    msg_list = MessageList()
    assert msg_list is not None

    tool_call = ToolCallWidget(tool_name="run_command", args={"command": "ls"}, success=True, output="output")
    assert tool_call.tool_name == "run_command"
    assert tool_call.success is True

    diff = DiffView()
    assert diff is not None

    beliefs = BeliefCard()
    assert beliefs is not None

    evidence = EvidenceTable()
    assert evidence is not None

    status = TUIStatusBar()
    assert status is not None

    store = SessionStore()
    session_screen = SessionScreen(store)
    assert session_screen is not None

    chat_screen = ChatScreen()
    assert chat_screen is not None
