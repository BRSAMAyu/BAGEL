"""Tests for bagel.genesis.mpd module."""
from __future__ import annotations

import tempfile
from pathlib import Path

from bagel.genesis.mpd import MasterProgressDocument, PhaseSnapshot, SliceSnapshot, CostSnapshot
from bagel.genesis.mission import PhaseStatus


class TestPhaseSnapshot:
    def test_creation_defaults(self):
        ps = PhaseSnapshot(id="test", name="Test", status=PhaseStatus.PENDING)
        assert ps.id == "test"
        assert ps.started_at == 0.0
        assert ps.completed_at == 0.0
        assert ps.commit_sha == ""


class TestSliceSnapshot:
    def test_creation(self):
        ss = SliceSnapshot(id="slice_1", name="Slice One", status="pending")
        assert ss.id == "slice_1"
        assert ss.status == "pending"


class TestCostSnapshot:
    def test_creation_defaults(self):
        cs = CostSnapshot()
        assert cs.total_usd == 0.0
        assert cs.by_role == {}
        assert cs.total_tokens_in == 0


class TestMasterProgressDocument:
    def test_init_defaults(self):
        mpd = MasterProgressDocument()
        assert mpd.mission_type == "genesis"
        assert mpd.vision == ""
        assert mpd.product_name == ""
        assert mpd.current_phase is None
        assert mpd.completed_phases == []
        assert mpd.blocking_issues == []

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "progress.md"
            mpd = MasterProgressDocument(mission_type="genesis", vision="Build a great product", product_name="TestApp")
            mpd.update_cost(0.15, {"executor": 0.12, "reviewer": 0.03})
            mpd.add_blocking_issue("Missing config file")
            mpd.save(path)

            # Load into new instance
            loaded = MasterProgressDocument()
            loaded.load(path)
            assert loaded.mission_type == "genesis"
            assert loaded.product_name == "TestApp"
            # Note: phase parsing is partial in v1, focus on core fields

    def test_complete_phase_moves_to_correct_list(self):
        mpd = MasterProgressDocument()

        # Completed phase
        completed = PhaseSnapshot(id="phase_a", name="Phase A", status=PhaseStatus.COMPLETED)
        mpd.complete_phase(completed)
        assert len(mpd.completed_phases) == 1
        assert mpd.completed_phases[0].id == "phase_a"

        # Skipped phase
        skipped = PhaseSnapshot(id="phase_b", name="Phase B", status=PhaseStatus.SKIPPED)
        mpd.complete_phase(skipped)
        assert len(mpd.skipped_phases) == 1

        # Failed phase
        failed = PhaseSnapshot(id="phase_c", name="Phase C", status=PhaseStatus.FAILED)
        mpd.complete_phase(failed)
        assert len(mpd.failed_phases) == 1

    def test_add_resolve_blocking_issue(self):
        mpd = MasterProgressDocument()
        mpd.add_blocking_issue("Missing API key")
        assert len(mpd.blocking_issues) == 1

        mpd.resolve_blocking_issue("Missing API key")
        assert len(mpd.blocking_issues) == 0

    def test_update_cost(self):
        mpd = MasterProgressDocument()
        mpd.update_cost(total_usd=2.50, by_role={"executor": 2.0, "reviewer": 0.5}, tokens_in=5000, tokens_out=1000)
        assert mpd.cost.total_usd == 2.50
        assert mpd.cost.by_role["executor"] == 2.0
        assert mpd.cost.total_tokens_in == 5000

    def test_to_system_prompt_contains_key_sections(self):
        mpd = MasterProgressDocument(mission_type="genesis", product_name="TestApp")
        mpd.vision = "Build something great"

        phase = PhaseSnapshot(id="skeleton", name="Skeleton Era", status=PhaseStatus.RUNNING)
        mpd.update_phase(phase)

        prompt = mpd.to_system_prompt()
        assert "genesis" in prompt.lower()
        assert "skeleton" in prompt
        assert "TestApp" in prompt

    def test_add_key_file_deduplicates_and_trims(self):
        mpd = MasterProgressDocument()
        mpd.add_key_file("src/main.py")
        mpd.add_key_file("src/utils.py")
        mpd.add_key_file("src/main.py")  # duplicate
        assert len(mpd.key_files_modified) == 2
        assert "src/main.py" in mpd.key_files_modified