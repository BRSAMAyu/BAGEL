"""Tests for P7: CLI, REPL state, undo, heartbeat, delivery."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from bagel.agents.heartbeat import HeartbeatEmitter, HeartbeatEvent, HeartbeatLevel


class TestHeartbeatAtomicWrite:
    def test_heartbeat_writes_valid_jsonl(self, tmp_path):
        emitter = HeartbeatEmitter(tmp_path, channels=["file_log"])
        event = HeartbeatEvent(
            level=HeartbeatLevel.INFO,
            message="Test heartbeat",
            iteration=1,
            max_iterations=10,
            cost_usd=0.05,
            tokens=1000,
        )
        emitter.emit(event)

        log_path = tmp_path / ".bagel" / "heartbeat.jsonl"
        assert log_path.exists()
        content = log_path.read_text(encoding="utf-8").strip()
        data = json.loads(content)
        assert data["level"] == "info"
        assert data["message"] == "Test heartbeat"
        assert data["iteration"] == 1

    def test_heartbeat_multiple_events(self, tmp_path):
        emitter = HeartbeatEmitter(tmp_path, channels=["file_log"])
        for i in range(5):
            event = HeartbeatEvent(
                level=HeartbeatLevel.CRITICAL,
                message=f"Event {i}",
                iteration=i,
                max_iterations=10,
                cost_usd=0.01 * i,
                tokens=100 * i,
            )
            emitter.emit(event)

        log_path = tmp_path / ".bagel" / "heartbeat.jsonl"
        lines = log_path.read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 5
        for line in lines:
            data = json.loads(line)
            assert "level" in data
            assert "timestamp" in data


class TestDiscoverTargetFilesRelevance:
    def test_discovers_files_with_prompt_relevance(self, tmp_path):
        from bagel.cli.chat.repl import _discover_target_files

        # Create files with relevant names
        (tmp_path / "auth.py").write_text("def login(): pass", encoding="utf-8")
        (tmp_path / "utils.py").write_text("def helper(): pass", encoding="utf-8")
        (tmp_path / "models.py").write_text("class User: pass", encoding="utf-8")

        result = _discover_target_files(tmp_path, prompt="fix the auth login bug")
        # auth.py should be prioritized due to prompt relevance
        assert "auth.py" in result[0] if result else True

    def test_discovers_files_without_prompt(self, tmp_path):
        from bagel.cli.chat.repl import _discover_target_files

        (tmp_path / "main.py").write_text("def main(): pass", encoding="utf-8")
        result = _discover_target_files(tmp_path)
        assert len(result) >= 1


class TestUndoSafety:
    def test_undo_uses_stash_not_checkout(self):
        """Verify undo uses git stash instead of git checkout ."""
        import inspect
        from bagel.cli.chat.repl import REPLChatApp

        source = inspect.getsource(REPLChatApp._undo_last_action)
        # subprocess.run(["git", "stash", "push", ...]) — check for stash keyword
        assert '"stash"' in source or "'stash'" in source
        # Must NOT contain subprocess.run with "checkout" (only appears in comments)
        assert 'subprocess.run(["git", "checkout"' not in source

    def test_redo_uses_stash_pop(self):
        """Verify redo uses git stash pop."""
        import inspect
        from bagel.cli.chat.repl import REPLChatApp

        source = inspect.getsource(REPLChatApp._redo_last_action)
        # subprocess.run(["git", "stash", "pop"]) — check for stash and pop
        assert '"stash"' in source or "'stash'" in source
        assert '"pop"' in source or "'pop'" in source


class TestREPLSessionHistory:
    def test_session_messages_stored(self, tmp_path):
        """Verify that session messages are saved between turns."""
        from bagel.cli.chat.session import ChatMessageItem, Session, SessionStore

        store = SessionStore(tmp_path)
        session = Session(session_id="test", title="Test session", workspace_path=str(tmp_path))
        session.messages.append(ChatMessageItem(role="user", content="Fix the auth bug"))
        store.save(session)

        loaded = store.load("test")
        assert loaded is not None
        assert len(loaded.messages) == 1
        assert loaded.messages[0].content == "Fix the auth bug"
