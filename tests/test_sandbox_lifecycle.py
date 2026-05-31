"""Tests for sandbox lifecycle management and Seatbelt profiles."""
import time

import pytest

from bagel.sandbox.lifecycle import (
    SandboxState,
    SandboxInstance,
    SandboxManager,
    generate_seatbelt_profile,
    has_seatbelt,
)


class TestSandboxState:
    def test_all_states(self):
        assert SandboxState.STARTING.value == "starting"
        assert SandboxState.RUNNING.value == "running"
        assert SandboxState.PAUSED.value == "paused"
        assert SandboxState.STOPPED.value == "stopped"
        assert SandboxState.ERROR.value == "error"
        assert SandboxState.MISSING.value == "missing"


class TestSandboxInstance:
    def test_creation(self):
        inst = SandboxInstance(sandbox_id="s1", sandbox_type="local", workspace="/tmp/ws")
        assert inst.state == SandboxState.STARTING
        assert inst.sandbox_type == "local"
        assert inst.age_seconds() >= 0


class TestSandboxManager:
    def test_register(self):
        mgr = SandboxManager()
        inst = mgr.register("s1", "local", "/tmp/ws")
        assert inst.sandbox_id == "s1"
        assert inst.state == SandboxState.STARTING

    def test_get(self):
        mgr = SandboxManager()
        mgr.register("s1", "local")
        assert mgr.get("s1") is not None
        assert mgr.get("nonexistent") is None

    def test_transition(self):
        mgr = SandboxManager()
        mgr.register("s1", "local")
        mgr.transition("s1", SandboxState.RUNNING)
        assert mgr.get("s1").state == SandboxState.RUNNING

    def test_transition_to_error(self):
        mgr = SandboxManager()
        mgr.register("s1", "local")
        mgr.transition("s1", SandboxState.ERROR, error="health check failed")
        assert mgr.get("s1").state == SandboxState.ERROR
        assert "health check" in mgr.get("s1").error_message

    def test_transition_unknown_sandbox(self):
        mgr = SandboxManager()
        mgr.transition("unknown", SandboxState.RUNNING)  # should not raise

    def test_list_by_state(self):
        mgr = SandboxManager()
        mgr.register("s1", "local")
        mgr.register("s2", "docker")
        mgr.transition("s1", SandboxState.RUNNING)
        running = mgr.list_by_state(SandboxState.RUNNING)
        assert len(running) == 1
        assert running[0].sandbox_id == "s1"

    def test_cleanup_stale(self):
        mgr = SandboxManager()
        inst = mgr.register("s1", "local")
        inst.created_at = time.time() - 36000  # 10 hours ago
        mgr.transition("s1", SandboxState.RUNNING)
        cleaned = mgr.cleanup_stale(max_age=3600)
        assert cleaned == 1
        assert mgr.get("s1").state == SandboxState.STOPPED

    def test_cleanup_not_stale(self):
        mgr = SandboxManager()
        mgr.register("s1", "local")
        mgr.transition("s1", SandboxState.RUNNING)
        cleaned = mgr.cleanup_stale(max_age=3600)
        assert cleaned == 0


class TestSeatbeltProfile:
    def test_workspace_profile(self):
        profile = generate_seatbelt_profile("/tmp/workspace")
        assert "version 1" in profile
        assert "/tmp/workspace" in profile
        assert "deny default" in profile
        assert "allow file-read" in profile
        assert "allow file-write" in profile
        assert "process-exec" in profile

    def test_read_only_profile(self):
        profile = generate_seatbelt_profile("/tmp/workspace", read_only=True)
        assert "deny file-write" in profile
        assert "allow file-read" in profile

    def test_has_seatbelt(self):
        # Just verify it doesn't crash
        result = has_seatbelt()
        assert isinstance(result, bool)
