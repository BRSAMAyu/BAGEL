"""Tests for Wave 5B Autopilot components: DecisionJournal, FailureModeDetector, TrustDomain, HeartbeatEmitter."""
from __future__ import annotations

import json
from pathlib import Path

from bagel.agents.decision_journal import DecisionEntry, DecisionJournal
from bagel.agents.failure_detector import FailureAction, FailureModeDetector
from bagel.agents.heartbeat import DeliveryPackage as DeliveryPackage
from bagel.agents.heartbeat import DiffStats, HeartbeatEvent, HeartbeatLevel
from bagel.agents.heartbeat import TestResults as TaskTestResults
from bagel.agents.heartbeat import CostReport as TaskCostReport
from bagel.cli.chat.trust import TrustDomain, TrustRule


# --- DecisionJournal ---

def test_journal_record_and_retrieve():
    j = DecisionJournal()
    entry = j.record("Modify auth.py", "Root cause in auth middleware", 0.85)
    assert entry.step_id == "step_0001"
    assert entry.confidence == 0.85
    assert len(j.entries) == 1


def test_journal_update_outcome():
    j = DecisionJournal()
    entry = j.record("Test change", "Checking", 0.5)
    j.update_outcome("step_0001", "test passed")
    assert j.entries[0].outcome == "test passed"


def test_journal_to_prompt_context():
    j = DecisionJournal()
    j.record("Change A", "Reason A", 0.9)
    j.record("Change B", "Reason B", 0.7)
    context = j.to_prompt_context()
    assert "Change A" in context
    assert "Change B" in context
    assert "0.90" in context


def test_journal_save_load(tmp_path):
    j = DecisionJournal()
    j.record("Decision 1", "Reason 1", 0.8)
    j.record("Decision 2", "Reason 2", 0.6)

    path = tmp_path / "journal.json"
    j.save(path)

    loaded = DecisionJournal.load(path)
    assert loaded.entry_count == 2
    assert loaded.entries[0].decision == "Decision 1"
    assert loaded.entries[1].confidence == 0.6


def test_journal_load_continues_numbering(tmp_path):
    j = DecisionJournal()
    j.record("D1", "R1", 0.5)
    j.record("D2", "R2", 0.5)
    path = tmp_path / "journal.json"
    j.save(path)

    loaded = DecisionJournal.load(path)
    new_entry = loaded.record("D3", "R3", 0.5)
    assert new_entry.step_id == "step_0003"


def test_journal_empty_context():
    j = DecisionJournal()
    assert j.to_prompt_context() == ""


# --- FailureModeDetector ---

def test_detector_continue_on_few_failures():
    d = FailureModeDetector()
    d.record_failure("ImportError: no module", "main.py", 0.7)
    analysis = d.check()
    assert analysis.action == FailureAction.CONTINUE


def test_detector_switch_strategy():
    d = FailureModeDetector(max_same_cause=3)
    for _ in range(4):
        d.record_failure("AssertionError: expected True got False", "main.py", 0.5)
    analysis = d.check()
    assert analysis.action == FailureAction.SWITCH_STRATEGY
    assert analysis.pattern == "same_root_cause"


def test_detector_request_hint():
    d = FailureModeDetector(max_same_cause=10, max_same_file=3)  # high same_cause threshold
    errors = [
        "TypeError: expected str got int",
        "ValueError: invalid literal",
        "AttributeError: no attribute 'x'",
        "KeyError: 'missing_key'",
    ]
    for err in errors:
        d.record_failure(err, "auth/middleware.py", 0.6)
    analysis = d.check()
    assert analysis.action == FailureAction.REQUEST_HINT
    assert analysis.pattern == "same_file_loop"


def test_detector_low_confidence():
    d = FailureModeDetector(max_same_cause=10, max_same_file=10, confidence_threshold=0.3)
    errors = [
        "SyntaxError: invalid syntax line 1",
        "IndentationError at line 5",
        "TabError at line 10",
        "ImportError from module xyz",
    ]
    for err in errors:
        d.record_failure(err, f"file_{hash(err) % 100}.py", 0.1)
    analysis = d.check()
    assert analysis.action == FailureAction.PAUSE_AND_REPORT


def test_detector_reset():
    d = FailureModeDetector()
    d.record_failure("Error", "f.py", 0.5)
    d.reset()
    analysis = d.check()
    assert analysis.action == FailureAction.CONTINUE


# --- TrustDomain ---

def test_trust_default_rules():
    td = TrustDomain()
    assert td.verify("view", "src/main.py") == "allow"
    assert td.verify("search_dir", "src/") == "allow"
    assert td.verify("str_replace", "src/main.py") == "shadow"
    assert td.verify("run_tests", "src/") == "shadow"
    assert td.verify("unknown_tool", "src/") == "ask"


def test_trust_network_whitelist():
    td = TrustDomain()
    assert not td.is_network_allowed("evil.com")
    td._network_whitelist = {"pypi.org", "*.github.com"}
    assert td.is_network_allowed("pypi.org")
    assert td.is_network_allowed("api.github.com")
    assert not td.is_network_allowed("evil.com")


def test_trust_save_default_config(tmp_path):
    td = TrustDomain()
    config_path = tmp_path / ".bagel" / "trust.yaml"
    td.save_default_config(config_path)
    assert config_path.exists()

    loaded = TrustDomain.from_config(config_path)
    assert loaded.verify("view", "anything") == "allow"
    assert loaded.verify("str_replace", "anything") == "shadow"


def test_trust_from_nonexistent_config():
    td = TrustDomain.from_config(Path("/nonexistent/trust.yaml"))
    assert td.verify("view", "any") == "allow"


# --- TrustRule matching ---

def test_trust_rule_matching():
    r = TrustRule(tool="view", scope="**", policy="allow")
    assert r.matches("view", "src/main.py")
    assert not r.matches("str_replace", "src/main.py")

    r2 = TrustRule(tool="*", scope="src/**", policy="shadow")
    assert r2.matches("str_replace", "src/main.py")
    assert not r2.matches("str_replace", "tests/test_main.py")


# --- HeartbeatEvent ---

def test_heartbeat_event_to_dict():
    event = HeartbeatEvent(
        level=HeartbeatLevel.MILESTONE,
        message="Iteration 5 complete",
        iteration=5,
        max_iterations=20,
        cost_usd=0.05,
        tokens=10000,
    )
    d = event.to_dict()
    assert d["level"] == "milestone"
    assert d["iteration"] == 5
    assert d["cost_usd"] == 0.05


def test_heartbeat_emitter_file_log(tmp_path):
    from bagel.agents.heartbeat import HeartbeatEmitter
    emitter = HeartbeatEmitter(tmp_path, channels=["file_log"])
    event = HeartbeatEvent(
        level=HeartbeatLevel.INFO,
        message="Running",
        iteration=1,
        max_iterations=10,
        cost_usd=0.01,
        tokens=1000,
    )
    emitter.emit(event)
    log_path = tmp_path / ".bagel" / "heartbeat.jsonl"
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["message"] == "Running"


# --- DeliveryPackage ---

def test_delivery_package_present():
    pkg = DeliveryPackage(
        summary="Refactored auth middleware to use JWT",
        confidence=0.92,
        diff_stats=DiffStats(files_changed=3, lines_added=45, lines_removed=12),
        test_results=TaskTestResults(passed=12, failed=0, total=12),
        cost_report=TaskCostReport(total_tokens=50000, total_cost_usd=0.15),
        iterations_used=7,
        wall_clock_seconds=1800,
        review_hints=["auth/middleware.py: JWT token validation logic"],
    )
    report = pkg.present()
    assert "Refactored auth middleware" in report
    assert "92%" in report
    assert "45 / -12" in report
    assert "$0.1500" in report
    assert "[a]ccept" in report
