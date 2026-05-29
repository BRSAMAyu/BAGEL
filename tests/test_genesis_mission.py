"""Tests for bagel.genesis.mission module."""
from __future__ import annotations

from bagel.genesis.mission import (
    PhaseStatus,
    Phase,
    PhaseResult,
    DeliveryPackage,
    Mission,
    MissionType,
    GenesisMission,
    SentinelMission,
    create_mission,
)


class TestPhaseStatus:
    def test_all_statuses_present(self):
        assert PhaseStatus.PENDING.value == "pending"
        assert PhaseStatus.RUNNING.value == "running"
        assert PhaseStatus.COMPLETED.value == "completed"
        assert PhaseStatus.SKIPPED.value == "skipped"
        assert PhaseStatus.FAILED.value == "failed"


class TestPhase:
    def test_phase_creation(self):
        p = Phase(
            id="test_phase",
            name="Test Phase",
            description="A test phase",
        )
        assert p.id == "test_phase"
        assert p.name == "Test Phase"
        assert p.status == PhaseStatus.PENDING
        assert p.started_at == 0.0
        assert p.completed_at == 0.0
        assert p.required is True
        assert p.skip_for == []

    def test_phase_duration_seconds_method(self):
        p = Phase(
            id="test",
            name="Test",
            description="",
            started_at=100.0,
            completed_at=150.0,
        )
        assert p.duration_seconds() == 50.0


class TestPhaseResult:
    def test_phase_result_minimal(self):
        result = PhaseResult(
            phase_id="test",
            success=True,
        )
        assert result.success is True
        assert result.completed_items == []
        assert result.failed_items == []
        assert result.duration_seconds == 0.0

    def test_phase_result_with_items(self):
        result = PhaseResult(
            phase_id="test",
            success=True,
            completed_items=["feature_a", "feature_b"],
            failed_items=["broken_thing"],
        )
        assert len(result.completed_items) == 2
        assert len(result.failed_items) == 1


class TestDeliveryPackage:
    def test_delivery_package_requires_mission_type(self):
        pkg = DeliveryPackage(
            mission_type=MissionType.GENESIS,
            workspace_path="/tmp/test",
            product_name="TestProduct",
            success=True,
        )
        assert pkg.mission_type == MissionType.GENESIS
        assert pkg.completed_phases == []
        assert pkg.skipped_phases == []
        assert pkg.failed_phases == []


class TestGenesisMission:
    def test_get_phases_returns_9_phases(self):
        mission = GenesisMission()
        phases = mission.get_phases()
        assert len(phases) == 9

    def test_get_mission_type_returns_genesis(self):
        mission = GenesisMission()
        assert mission.get_mission_type() == MissionType.GENESIS

    def test_can_skip_phase_taste_kernel_project_types(self):
        mission = GenesisMission()
        # taste_kernel has skip_for=["cli_tool", "library"]
        assert mission.can_skip_phase("taste_kernel", "cli_tool") is True
        assert mission.can_skip_phase("taste_kernel", "library") is True
        assert mission.can_skip_phase("taste_kernel", "web_app") is False

    def test_cannot_skip_required_phase(self):
        mission = GenesisMission()
        # vision_intake is required, cannot skip even for cli_tool
        assert mission.can_skip_phase("vision_intake", "cli_tool") is False

    def test_get_phase_by_id(self):
        mission = GenesisMission()
        phase = mission.get_phase_by_id("skeleton")
        assert phase is not None
        assert phase.id == "skeleton"
        assert phase.name == "Skeleton Era"


class TestSentinelMission:
    def test_get_phases_returns_6_phases(self):
        mission = SentinelMission()
        phases = mission.get_phases()
        assert len(phases) == 6

    def test_get_mission_type_returns_sentinel(self):
        mission = SentinelMission()
        assert mission.get_mission_type() == MissionType.SENTINEL

    def test_all_phases_required(self):
        mission = SentinelMission()
        for phase in mission.get_phases():
            assert phase.required is True

    def test_get_constitution_schema(self):
        mission = SentinelMission()
        schema = mission.get_constitution_schema()
        assert "scope_glob" in schema["properties"]
        assert "severity_threshold" in schema["properties"]


class TestCreateMission:
    def test_create_genesis_mission(self):
        mission = create_mission("genesis")
        assert isinstance(mission, GenesisMission)

    def test_create_sentinel_mission(self):
        mission = create_mission("sentinel")
        assert isinstance(mission, SentinelMission)

    def test_create_by_mission_type_enum(self):
        mission = create_mission(MissionType.GENESIS)
        assert isinstance(mission, GenesisMission)

    def test_create_unknown_raises(self):
        try:
            create_mission("unknown")
        except ValueError as e:
            assert "Unknown mission type" in str(e)