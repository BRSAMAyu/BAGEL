"""Tests for bagel.genesis.exploration module."""
from __future__ import annotations

import tempfile
from pathlib import Path

from bagel.genesis.exploration import (
    ExplorationFinding,
    ExplorationReport,
    ExplorationOrchestrator,
)


class TestExplorationFinding:
    def test_creation(self):
        f = ExplorationFinding(
            file_path="src/main.py",
            category="security",
            severity="critical",
            description="Hardcoded secret found",
            line_number=42,
        )
        assert f.file_path == "src/main.py"
        assert f.category == "security"
        assert f.severity == "critical"
        assert f.line_number == 42


class TestExplorationReport:
    def test_creation(self):
        report = ExplorationReport(
            findings=[],
            files_explored=10,
            rounds_completed=4,
            duration_seconds=1.5,
        )
        assert report.files_explored == 10
        assert report.critical_count == 0
        assert report.high_count == 0

    def test_critical_and_high_counts(self):
        report = ExplorationReport(
            findings=[
                ExplorationFinding("a.py", "security", "critical", "x"),
                ExplorationFinding("b.py", "security", "critical", "y"),
                ExplorationFinding("c.py", "security", "high", "z"),
            ],
        )
        assert report.critical_count == 2
        assert report.high_count == 1


class TestExplorationOrchestrator:
    def test_run_returns_report(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            (ws / "main.py").write_text("def hello(): pass", encoding="utf-8")

            orch = ExplorationOrchestrator(ws, max_rounds=2)
            report = orch.run()

            assert isinstance(report, ExplorationReport)
            assert report.files_explored >= 1
            assert report.rounds_completed == 2
            assert report.duration_seconds >= 0

    def test_classify_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            orch = ExplorationOrchestrator(ws)

            assert orch._classify_file(Path("test_foo.py")) == "test"
            assert orch._classify_file(Path("settings.py")) == "config"
            assert orch._classify_file(Path("api/routes.py")) == "api"
            assert orch._classify_file(Path("domain/models.py")) == "core"
            assert orch._classify_file(Path("vendor/lib.py")) == "dependency"
            assert orch._classify_file(Path("utils/helper.py")) == "other"

    def test_extract_imports(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            py_file = ws / "example.py"
            py_file.write_text(
                "import os\nimport sys\nfrom pathlib import Path\n",
                encoding="utf-8",
            )

            orch = ExplorationOrchestrator(ws)
            imports = orch._extract_imports(py_file)
            assert "os" in imports
            assert "sys" in imports
            assert "pathlib" in imports

    def test_identify_entry_points(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            (ws / "app.py").write_text(
                '@app.get("/health")\ndef health(): pass\n',
                encoding="utf-8",
            )
            (ws / "cli.py").write_text(
                "import typer\napp = typer.Typer()\n",
                encoding="utf-8",
            )

            orch = ExplorationOrchestrator(ws)
            orch._discover_files()
            entry_points = orch._identify_entry_points(ws)
            assert any("GET" in ep and "/health" in ep for ep in entry_points)
            assert any("typer" in ep for ep in entry_points)

    def test_detects_security_patterns(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ws = Path(tmpdir)
            (ws / "main.py").write_text(
                'api_key = "sk-1234567890abcdef"\npassword = "supersecret123"\n',
                encoding="utf-8",
            )

            orch = ExplorationOrchestrator(ws, max_rounds=2)
            report = orch.run()
            assert len(report.findings) >= 1
            assert any(f.category == "security" for f in report.findings)
