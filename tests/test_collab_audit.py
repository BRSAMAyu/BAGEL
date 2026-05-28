"""Tests for Wave 5G: Collaboration + Web Companion + Audit Log."""
from __future__ import annotations

import json
import time
from pathlib import Path

from bagel.collab.knowledge_base import KnowledgeBase
from bagel.collab.web_companion import WebCompanion, CompanionState
from bagel.collab.visual_verifier import VisualVerifier, VisualCheckResult
from bagel.security.audit_log import AuditLog, AuditEntry


# --- KnowledgeBase ---

def test_kb_load(tmp_path):
    bagel_dir = tmp_path / ".bagel"
    bagel_dir.mkdir()
    (bagel_dir / "conventions.md").write_text(
        "# Conventions\n- Use dependency injection\n- Use utcnow()\n", encoding="utf-8"
    )
    kb = KnowledgeBase(tmp_path)
    content = kb.load()
    assert "dependency injection" in content


def test_kb_system_prompt(tmp_path):
    bagel_dir = tmp_path / ".bagel"
    bagel_dir.mkdir()
    (bagel_dir / "conventions.md").write_text("Use type hints\n", encoding="utf-8")
    kb = KnowledgeBase(tmp_path)
    kb.load()
    section = kb.to_system_prompt_section()
    assert "<conventions>" in section
    assert "type hints" in section


def test_kb_empty(tmp_path):
    kb = KnowledgeBase(tmp_path)
    kb.load()
    assert kb.conventions == ""
    assert kb.to_system_prompt_section() == ""


def test_kb_check_violation(tmp_path):
    bagel_dir = tmp_path / ".bagel"
    bagel_dir.mkdir()
    (bagel_dir / "conventions.md").write_text(
        "- Use utcnow() instead of datetime.now()\n- Use dependency injection, not global variables\n",
        encoding="utf-8",
    )
    kb = KnowledgeBase(tmp_path)
    kb.load()
    violations = kb.check_violation("x = datetime.now()")
    assert len(violations) >= 1
    assert any("utcnow" in v for v in violations)


def test_kb_no_violation(tmp_path):
    bagel_dir = tmp_path / ".bagel"
    bagel_dir.mkdir()
    (bagel_dir / "conventions.md").write_text("- Use type hints\n", encoding="utf-8")
    kb = KnowledgeBase(tmp_path)
    kb.load()
    violations = kb.check_violation("x = 1 + 2")
    assert violations == []


# --- CompanionState ---

def test_companion_state():
    state = CompanionState()
    state.mode = "build"
    state.model = "MiniMax-M2.7"
    state.iteration = 5
    state.max_iterations = 20
    state.tokens_used = 15000
    state.cost_usd = 0.047
    j = state.to_json()
    data = json.loads(j)
    assert data["mode"] == "build"
    assert data["cost_usd"] == 0.047


# --- WebCompanion ---

def test_web_companion_url():
    state = CompanionState()
    companion = WebCompanion(state)
    assert "127.0.0.1" in companion.url
    assert companion.auth_token


def test_web_companion_osc8():
    companion = WebCompanion()
    link = companion.format_osc8_link()
    assert "BAGEL Web Companion" in link
    assert "127.0.0.1" in link


def test_web_companion_start_stop():
    companion = WebCompanion()
    url = companion.start()
    assert "127.0.0.1" in url
    companion.stop()


# --- VisualVerifier ---

def test_visual_verify_no_screenshot():
    verifier = VisualVerifier()
    result = verifier.verify(b"", "Button should be blue")
    assert not result.matches_expectation


def test_visual_verify_with_data():
    verifier = VisualVerifier()
    result = verifier.verify(b"\x89PNG...", "Login form visible")
    assert result.matches_expectation
    assert result.confidence > 0


def test_visual_layout_shift():
    verifier = VisualVerifier()
    result = verifier.check_layout_shift(b"before", b"after")
    assert result.matches_expectation


def test_visual_layout_shift_missing():
    verifier = VisualVerifier()
    result = verifier.check_layout_shift(b"", b"after")
    assert not result.matches_expectation


# --- AuditLog ---

def test_audit_record():
    log = AuditLog()
    entry = log.record(action="file_edit", target="auth.py", risk_level="high")
    assert entry.action == "file_edit"
    assert entry.risk_level == "high"
    assert log.entry_count == 1


def test_audit_query():
    log = AuditLog()
    log.record(action="file_read", target="a.py")
    log.record(action="file_edit", target="b.py", risk_level="high")
    log.record(action="file_edit", target="c.py", risk_level="low")

    edits = log.query(action="file_edit")
    assert len(edits) == 2

    high = log.query(risk_level="high")
    assert len(high) == 1


def test_audit_query_since():
    log = AuditLog()
    log.record(action="old")
    cutoff = time.time() + 0.001
    time.sleep(0.002)
    log.record(action="new")

    results = log.query(since=cutoff)
    assert len(results) == 1
    assert results[0].action == "new"


def test_audit_save_load(tmp_path):
    log = AuditLog(log_dir=tmp_path)
    log.record(action="file_edit", target="auth.py", details={"lines": 10})
    log.record(action="commit", target="main")
    path = log.save("run-001")
    assert path is not None
    assert path.exists()

    loaded = AuditLog.load(path)
    assert loaded.entry_count == 2
    assert loaded.query(action="file_edit")[0].target == "auth.py"


def test_audit_high_risk_count():
    log = AuditLog()
    log.record(action="a", risk_level="high")
    log.record(action="b", risk_level="low")
    log.record(action="c", risk_level="dangerous")
    assert log.high_risk_count() == 2


def test_audit_load_missing(tmp_path):
    loaded = AuditLog.load(tmp_path / "nonexistent.jsonl")
    assert loaded.entry_count == 0
