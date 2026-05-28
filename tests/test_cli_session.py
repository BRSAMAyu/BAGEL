from __future__ import annotations

from pathlib import Path
from bagel.cli.chat.session import Session, SessionStore, ChatMessageItem


def test_session_store(tmp_path):
    store = SessionStore(store_dir=tmp_path)
    
    session = Session(
        session_id="run_test_123",
        title="Test Session",
        workspace_path=str(tmp_path),
    )
    session.messages.append(ChatMessageItem(role="user", content="hello"))
    
    store.save(session)
    
    # Reload check
    reloaded = store.load("run_test_123")
    assert reloaded is not None
    assert reloaded.title == "Test Session"
    assert len(reloaded.messages) == 1
    assert reloaded.messages[0].content == "hello"

    # List check
    lst = store.list_recent()
    assert len(lst) == 1
    assert lst[0].session_id == "run_test_123"

    # Delete check
    store.delete("run_test_123")
    assert store.load("run_test_123") is None
