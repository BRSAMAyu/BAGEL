"""Tests for core utilities: ID generation, error classes, EventType enum, sha256."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from bagel.core.errors import (
    BAGELError,
    BagelError,
    BudgetExceededError,
    EventStoreError,
    IdentityMismatchError,
    ModelGatewayError,
    ProbeError,
    RevisionError,
    SandboxError,
    SandboxPolicyError,
    SchemaValidationError,
)
from bagel.core.ids import (
    deterministic_ids,
    make_id,
    new_action_id,
    new_artifact_id,
    new_belief_id,
    new_decision_id,
    new_edge_id,
    new_event_id,
    new_feedback_id,
    new_matrix_id,
    new_probe_id,
    new_probe_result_id,
    new_run_id,
    new_snapshot_id,
    new_task_id,
    reset_counters,
)
from bagel.event_store.events import EVENT_TYPES
from bagel.schemas.base import EventType, sha256_file, sha256_text


# ---------------------------------------------------------------------------
# ID generation: readable sequential IDs
# ---------------------------------------------------------------------------

class TestSequentialIDs:
    def test_belief_ids_sequential(self):
        reset_counters()
        id1 = new_belief_id()
        id2 = new_belief_id()
        assert id1 == "belief_00001"
        assert id2 == "belief_00002"

    def test_action_ids_sequential(self):
        reset_counters()
        id1 = new_action_id()
        id2 = new_action_id()
        assert id1 == "action_00001"
        assert id2 == "action_00002"

    def test_task_ids_sequential(self):
        reset_counters()
        id1 = new_task_id()
        id2 = new_task_id()
        assert id1 == "task_00001"
        assert id2 == "task_00002"

    def test_feedback_ids_sequential(self):
        reset_counters()
        id1 = new_feedback_id()
        id2 = new_feedback_id()
        assert id1 == "feedback_00001"
        assert id2 == "feedback_00002"

    def test_probe_ids_sequential(self):
        reset_counters()
        id1 = new_probe_id()
        id2 = new_probe_id()
        assert id1 == "probe_00001"
        assert id2 == "probe_00002"

    def test_matrix_ids_sequential(self):
        reset_counters()
        id1 = new_matrix_id()
        id2 = new_matrix_id()
        assert id1 == "matrix_00001"
        assert id2 == "matrix_00002"

    def test_decision_ids_sequential(self):
        reset_counters()
        id1 = new_decision_id()
        id2 = new_decision_id()
        assert id1 == "decision_00001"
        assert id2 == "decision_00002"

    def test_artifact_ids_sequential(self):
        reset_counters()
        id1 = new_artifact_id()
        id2 = new_artifact_id()
        assert id1 == "artifact_00001"
        assert id2 == "artifact_00002"

    def test_probe_result_ids_sequential(self):
        reset_counters()
        id1 = new_probe_result_id()
        id2 = new_probe_result_id()
        assert id1 == "probe_result_00001"
        assert id2 == "probe_result_00002"

    def test_run_id_format(self):
        run_id = new_run_id()
        assert run_id.startswith("run_")
        assert len(run_id) > 4

    def test_run_id_deterministic(self):
        assert new_run_id(deterministic="my_run") == "my_run"

    def test_event_id_format(self):
        eid = new_event_id()
        assert eid.startswith("evt_")

    def test_snapshot_id_format(self):
        sid = new_snapshot_id()
        assert sid.startswith("snap_")

    def test_edge_id_format(self):
        eid = new_edge_id()
        assert eid.startswith("edge_")

    def test_reset_counters(self):
        _ = new_belief_id()
        reset_counters()
        id_after = new_belief_id()
        assert id_after == "belief_00001"

    def test_separate_counters_per_prefix(self):
        reset_counters()
        b1 = new_belief_id()
        a1 = new_action_id()
        b2 = new_belief_id()
        assert b1 == "belief_00001"
        assert a1 == "action_00001"
        assert b2 == "belief_00002"


# ---------------------------------------------------------------------------
# Deterministic mode
# ---------------------------------------------------------------------------

class TestDeterministicMode:
    def test_deterministic_ids_context_manager(self):
        reset_counters()
        with deterministic_ids():
            id1 = make_id("test")
            id2 = make_id("test")
        assert id1 == "test_00001"
        assert id2 == "test_00002"

    def test_deterministic_mode_resets_on_exit(self):
        reset_counters()
        with deterministic_ids():
            _ = make_id("ctx")
        # After exiting the context, mode should be non-deterministic again
        # The ID will use new_id (uuid-based), so it should still start with prefix
        uid = make_id("post")
        assert uid.startswith("post_")
        # It should NOT be sequential deterministic (i.e., not post_00001)
        assert uid != "post_00001"

    def test_deterministic_nested(self):
        reset_counters()
        with deterministic_ids():
            id1 = make_id("outer")
            with deterministic_ids():
                id2 = make_id("outer")
            id3 = make_id("outer")
        assert id1 == "outer_00001"
        assert id2 == "outer_00001"  # new counters in nested context
        assert id3 == "outer_00002"  # restored outer counters


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------

class TestErrorClasses:
    def test_bagel_error_is_exception(self):
        assert issubclass(BagelError, Exception)

    def test_bagel_error_alias(self):
        assert BAGELError is BagelError

    def test_schema_validation_error_inherits(self):
        assert issubclass(SchemaValidationError, BagelError)

    def test_sandbox_policy_error_inherits(self):
        assert issubclass(SandboxPolicyError, BagelError)

    def test_budget_exceeded_error_inherits(self):
        assert issubclass(BudgetExceededError, BagelError)

    def test_event_store_error_inherits(self):
        assert issubclass(EventStoreError, BagelError)

    def test_sandbox_error_inherits(self):
        assert issubclass(SandboxError, BagelError)

    def test_probe_error_inherits(self):
        assert issubclass(ProbeError, BagelError)

    def test_revision_error_inherits(self):
        assert issubclass(RevisionError, BagelError)

    def test_model_gateway_error_inherits(self):
        assert issubclass(ModelGatewayError, BagelError)

    def test_identity_mismatch_error_inherits(self):
        assert issubclass(IdentityMismatchError, BagelError)

    def test_error_hierarchy_catchable_as_base(self):
        with pytest.raises(BagelError):
            raise SchemaValidationError("schema fail")

        with pytest.raises(BagelError):
            raise BudgetExceededError("budget exceeded")


# ---------------------------------------------------------------------------
# EventType enum
# ---------------------------------------------------------------------------

class TestEventType:
    def test_event_type_registry_matches_event_store(self):
        assert {member.value for member in EventType} == EVENT_TYPES

    def test_core_event_types_exist(self):
        expected = [
            "TaskStarted",
            "RepoPrepared",
            "GraphInitialized",
            "BeliefCommitted",
            "BeliefValidated",
            "ActionProposed",
            "ActionExecuted",
            "FeedbackReceived",
            "SignalQualityLabeled",
            "ArbiterDecisionMade",
            "BeliefRevised",
            "BeliefRetired",
            "BeliefStaled",
            "BeliefSurvived",
            "TaskSucceeded",
            "TaskFailed",
            "FinalReportGenerated",
        ]
        for name in expected:
            assert name in EventType.__members__, f"Missing EventType: {name}"

    def test_probe_event_types(self):
        probe_events = [
            "ProbeProposed",
            "ProbeSanityChecked",
            "ProbeExecuted",
            "ProbeResultReceived",
        ]
        for name in probe_events:
            assert name in EventType.__members__, f"Missing probe EventType: {name}"

    def test_audit_event_types(self):
        audit_events = [
            "AttributionCycleStarted",
            "ShadowGraphProjected",
            "AuditRequested",
            "AuditCompleted",
            "EvidenceMatrixBuilt",
        ]
        for name in audit_events:
            assert name in EventType.__members__, f"Missing audit EventType: {name}"

    def test_misc_event_types(self):
        misc = [
            "ActionRegenerated",
            "SafeRevisionChecked",
            "IdentityMismatchAlert",
            "ModelCallRecorded",
            "PromptRegistrySnapshot",
            "TiebreakerProbeInconclusive",
            "AutomaticRollbackExecuted",
            "ShadowWorkspaceCreated",
            "StaleActionReactivated",
            "RepoMetadataDetected",
            "DependencyInstallDetected",
            "BenchmarkStarted",
            "BenchmarkFinished",
            "BudgetPartitionUpdated",
            "BudgetExhausted",
            "ModelCallRetried",
            "IterationStarted",
            "IterationEnded",
        ]
        for name in misc:
            assert name in EventType.__members__, f"Missing misc EventType: {name}"

    def test_event_type_values_match_names(self):
        for member in EventType:
            assert member.value == member.name


# ---------------------------------------------------------------------------
# SHA-256 functions
# ---------------------------------------------------------------------------

class TestSHA256:
    def test_sha256_text_deterministic(self):
        text = "hello bagel"
        h = sha256_text(text)
        expected = hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert h == expected

    def test_sha256_text_empty(self):
        h = sha256_text("")
        assert isinstance(h, str)
        assert len(h) == 64

    def test_sha256_file(self, tmp_path: Path):
        content = "test file content\n"
        f = tmp_path / "test.txt"
        f.write_text(content, encoding="utf-8")
        result = sha256_file(f)
        expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
        assert result == expected

    def test_sha256_file_large(self, tmp_path: Path):
        # Write >1MB to exercise chunked reading
        content = "x" * (2 * 1024 * 1024)
        f = tmp_path / "large.bin"
        f.write_bytes(content.encode("utf-8"))
        result = sha256_file(f)
        expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
        assert result == expected
