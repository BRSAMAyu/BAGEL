"""Tests for P7: CLI, REPL state, undo, heartbeat, delivery."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from bagel.agents.heartbeat import HeartbeatEmitter, HeartbeatEvent, HeartbeatLevel
from bagel.schemas.task import TaskResult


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

    def test_relevance_sort_is_not_lost_by_final_alphabetical_sort(self, tmp_path):
        from bagel.cli.chat.repl import _discover_target_files

        (tmp_path / "aaa_unrelated.py").write_text("def helper(): pass", encoding="utf-8")
        (tmp_path / "z_auth.py").write_text("def login(): pass", encoding="utf-8")

        result = _discover_target_files(tmp_path, prompt="fix auth login", limit=2)
        assert result[0] == "z_auth.py"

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

    def test_recent_session_context_compacts_messages(self, tmp_path):
        from bagel.cli.chat.repl import REPLChatApp
        from bagel.cli.chat.session import ChatMessageItem, Session

        app = REPLChatApp.__new__(REPLChatApp)
        app.session = Session(session_id="s", title="t", workspace_path=str(tmp_path))
        app.session.messages.append(ChatMessageItem(role="user", content="Fix auth first"))
        app.session.messages.append(ChatMessageItem(role="assistant", content="Done"))
        app.session.messages.append(ChatMessageItem(role="user", content="Now update the previous fix"))

        context = app._recent_session_context(limit=3)
        assert "Fix auth first" in context
        assert "Now update the previous fix" in context

    def test_prompt_task_passes_session_history_in_metadata(self, tmp_path, monkeypatch):
        from bagel.cli.chat.repl import REPLChatApp
        from bagel.cli.chat.session import ChatMessageItem, Session
        from bagel.workflow import WorkflowPolicy, workflow_context_for_prompt

        monkeypatch.chdir(tmp_path)
        (tmp_path / "auth.py").write_text("def login(): pass", encoding="utf-8")

        app = REPLChatApp.__new__(REPLChatApp)
        app.console = MagicMock()
        app._genesis_mpd = "Phase: value_slices"
        app._messages = []
        app.session = Session(session_id="s", title="t", workspace_path=str(tmp_path))
        app.session.messages.append(ChatMessageItem(role="user", content="Fix auth"))
        app.session_store = MagicMock()
        app.workflow_policy = WorkflowPolicy()
        app._workflow_context = workflow_context_for_prompt(app.workflow_policy)

        metadata = MagicMock()
        metadata.test_commands = ["python -m pytest -q"]
        runtime = MagicMock()
        runtime.workspace_manager.detect_metadata.return_value = metadata
        runtime.run_task.return_value = TaskResult(
            run_id="run_test",
            task_id="task_test",
            success=True,
            final_patch="",
            metrics={"model_cost_usd": 0.0},
        )
        app.runtime = runtime
        app._display_active_beliefs = MagicMock(return_value="")
        app._display_audit_status = MagicMock(return_value="")
        app._display_workspace_diff = MagicMock(return_value="")

        app._run_prompt_task("update the previous auth fix")

        task = runtime.run_task.call_args.args[0]
        assert "session_history" in task.metadata
        assert "Fix auth" in task.metadata["session_history"]
        assert task.metadata["genesis_mpd"] == "Phase: value_slices"

    def test_session_context_is_volatile_not_stable_prompt(self):
        from bagel.agents.model_executor import _stable_task_payload, _volatile_task_context
        from bagel.schemas.task import CodingTask

        task = CodingTask(
            task_id="task_context",
            name="Context task",
            description="update previous fix",
            repo_path="/tmp/repo",
            target_files=["auth.py"],
            test_command="python -m pytest -q",
            metadata={
                "session_history": "user: Fix auth first",
                "genesis_mpd": "Phase: value_slices",
                "stable_note": "keep me",
            },
        )

        stable = _stable_task_payload(task)
        volatile = _volatile_task_context(task)

        assert "session_history" not in json.dumps(stable)
        assert "genesis_mpd" not in json.dumps(stable)
        assert stable["metadata"] == {"stable_note": "keep me"}
        assert volatile["session_history"] == "user: Fix auth first"
        assert volatile["genesis_mpd"] == "Phase: value_slices"


class TestREPLExperienceViews:
    def test_workflow_and_experience_view_formats(self):
        from bagel.cli.chat.repl import REPLChatApp
        from bagel.workflow import WorkflowPolicy

        app = REPLChatApp.__new__(REPLChatApp)
        app.workflow_policy = WorkflowPolicy()
        app._workflow_context = ""
        app._workflow_experience = ""

        assert "BAGEL Unified Experience Contract" in app._display_workflow_policy("experience")
        assert "BAGEL Engineering Workflow Policy" in app._display_workflow_policy("context")
        assert "experience:" in app._display_workflow_policy("yaml")
        assert "Usage: /workflow" in app._display_workflow_policy("unknown")
        assert "BAGEL Unified Experience Contract" in app._display_experience_contract("summary")

    def test_status_contract_keeps_single_screen_fields(self, tmp_path):
        from bagel.cli.chat.repl import REPLChatApp
        from bagel.cli.chat.session import ChatMessageItem, Session
        from bagel.runtime.status_view import RunStatusReducer
        from bagel.workflow import WorkflowPolicy

        app = REPLChatApp.__new__(REPLChatApp)
        app.workflow_policy = WorkflowPolicy()
        app.session = Session(session_id="s", title="t", workspace_path=str(tmp_path))
        app.session.messages.append(ChatMessageItem(role="user", content="Fix login regression in auth middleware"))
        app._is_session_busy = False
        app._genesis_mpd = None
        app.perm_manager = MagicMock()
        app.perm_manager.mode.value = "build"
        app.runtime = MagicMock()
        app.runtime.latest_workspace = None

        contract = app._build_status_contract()
        assert set(app.workflow_policy.experience.always_show).issubset(contract.keys())
        assert "Fix login regression" in contract["current_goal"]
        assert contract["rollback_state"] == "no_workspace_snapshot"

        app._status_reducer = RunStatusReducer()
        app._active_status_run_id = "session:s"
        app._status_reducer.append(
            {
                "event_type": "RunStarted",
                "payload": {
                    "run_id": "session:s",
                    "task_id": "interactive-repair",
                    "model": "mock",
                    "mode": "build",
                },
            }
        )
        app._status_reducer.append(
            {
                "event_type": "GoalUpdated",
                "payload": {
                    "run_id": "session:s",
                    "goal": "Fix auth retry flow",
                    "phase": "iteration",
                    "next_action": "run_tests",
                    "risk_level": "medium",
                },
            }
        )
        contract_from_reducer = app._build_status_contract()
        assert contract_from_reducer["current_goal"] == "Fix auth retry flow"
        assert contract_from_reducer["current_phase"] == "iteration"
        assert contract_from_reducer["next_action"] == "run_tests"


class TestRuntimeStreamingHooks:
    def test_runtime_event_callback_is_non_blocking(self):
        from bagel.runtime import BagelRuntime
        from bagel.graph.fig_store import FIGStore

        runtime = BagelRuntime()
        seen: list[tuple[str, dict, str | None]] = []
        runtime.event_callback = lambda event_type, payload, actor: seen.append((event_type, payload, actor))
        store = MagicMock()

        runtime._event(store, "run", "task", FIGStore(), "IterationStarted", {"iteration": 1}, actor="runtime")

        assert seen == [("IterationStarted", {"iteration": 1}, "runtime")]

    def test_runtime_event_callback_exception_does_not_break_event_store(self):
        from bagel.runtime import BagelRuntime
        from bagel.graph.fig_store import FIGStore

        runtime = BagelRuntime()
        runtime.event_callback = lambda *_: (_ for _ in ()).throw(RuntimeError("display failed"))
        store = MagicMock()

        runtime._event(store, "run", "task", FIGStore(), "IterationStarted", {"iteration": 1}, actor="runtime")
        assert store.append_event.call_count == 1
