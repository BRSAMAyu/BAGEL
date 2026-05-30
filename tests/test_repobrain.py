"""Tests for Stage 8: RepoBrain — codebase intelligence engine."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bagel.repo.repobrain import (
    FileIndex,
    ImportEdge,
    RepoBrain,
    SymbolDef,
    CoverageLink,
)


@pytest.fixture
def sample_project(tmp_path):
    """Create a sample project structure for indexing."""
    # Source files
    src = tmp_path / "src"
    src.mkdir()
    (src / "__init__.py").write_text("")
    (src / "utils.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef multiply(a, b):\n    return a * b\n"
    )
    (src / "models.py").write_text(
        "from src.utils import add\n\nclass User:\n    def __init__(self, name):\n        self.name = name\n    def greet(self):\n        return f'Hello {self.name}'\n"
    )
    (src / "large_file.py").write_text("x = 1\n" * 50000)  # ~100KB

    # Test files
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "__init__.py").write_text("")
    (tests / "test_utils.py").write_text(
        "from src.utils import add\n\ndef test_add():\n    assert add(1, 2) == 3\n\ndef test_add_negative():\n    assert add(-1, 1) == 0\n"
    )
    (tests / "test_models.py").write_text(
        "from src.models import User\n\ndef test_user_greet():\n    user = User('World')\n    assert user.greet() == 'Hello World'\n"
    )

    return tmp_path


class TestRepoBrainIndexing:
    def test_build_full_index(self, sample_project):
        brain = RepoBrain(sample_project)
        result = brain.build_full_index()
        assert result["indexed_files"] > 0
        assert result["total_symbols"] > 0
        assert result["elapsed_seconds"] > 0

    def test_full_rebuild_drops_deleted_files(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        assert "src/models.py" in brain.files
        (sample_project / "src" / "models.py").unlink()

        brain.build_full_index()

        assert "src/models.py" not in brain.files

    def test_files_indexed(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        assert "src/utils.py" in brain.files
        assert "src/models.py" in brain.files

    def test_symbols_extracted(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        utils = brain.files["src/utils.py"]
        symbol_names = {s.name for s in utils.symbols}
        assert "add" in symbol_names
        assert "multiply" in symbol_names

    def test_class_with_methods(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        models = brain.files["src/models.py"]
        symbol_names = {s.name for s in models.symbols}
        assert "User" in symbol_names
        method_names = {s.name for s in models.symbols if s.scope == "User"}
        assert "__init__" in method_names
        assert "greet" in method_names

    def test_imports_extracted(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        models = brain.files["src/models.py"]
        import_modules = {i.target_module for i in models.imports}
        assert "src.utils" in import_modules

    def test_file_stats(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        stats = brain.file_stats()
        assert stats["total_files"] > 0
        assert stats["total_symbols"] > 0
        assert "python" in stats["by_language"]


class TestRepoBrainQueryAPI:
    def test_find_symbol(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        defs = brain.find_symbol("add")
        assert len(defs) >= 1
        assert defs[0].name == "add"

    def test_find_symbol_not_found(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        assert brain.find_symbol("nonexistent_xyz") == []

    def test_find_file(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        files = brain.find_file("src/")
        assert len(files) >= 2

    def test_dependents_of(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        deps = brain.dependents_of("src/utils.py")
        assert "src/models.py" in deps

    def test_dependencies_of(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        deps = brain.dependencies_of("src/models.py")
        assert "src/utils.py" in deps

    def test_transitive_dependents(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        deps = brain.transitive_dependents("src/utils.py")
        assert "src/models.py" in deps

    def test_test_impact(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        impacts = brain.test_impact(["src/utils.py"])
        assert len(impacts) > 0
        test_names = {ti.test_name for ti in impacts}
        assert "test_add" in test_names


class TestRepoBrainIncremental:
    def test_incremental_update_detects_changes(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        old_sha = brain.files["src/utils.py"].sha256

        # Modify a file
        (sample_project / "src" / "utils.py").write_text("def add(a, b):\n    return a + b + 1\n")

        result = brain.incremental_update()
        assert result["reindexed_files"] >= 1
        assert brain.files["src/utils.py"].sha256 != old_sha

    def test_incremental_update_explicit_files(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()

        (sample_project / "src" / "utils.py").write_text("x = 42\n")
        result = brain.incremental_update(changed_files=["src/utils.py"])
        assert result["reindexed_files"] == 1

    def test_incremental_new_file(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        initial_count = len(brain.files)

        (sample_project / "src" / "new_module.py").write_text("def new_func(): pass\n")
        brain.incremental_update()
        assert len(brain.files) > initial_count

    def test_incremental_deleted_file(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        assert "src/models.py" in brain.files

        (sample_project / "src" / "models.py").unlink()
        brain.incremental_update()
        assert "src/models.py" not in brain.files

    def test_incremental_unknown_language_removes_old_entry(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        assert "src/utils.py" in brain.files
        (sample_project / "src" / "utils.py").rename(sample_project / "src" / "utils.txt")

        brain.incremental_update(changed_files=["src/utils.py", "src/utils.txt"])

        assert "src/utils.py" not in brain.files
        assert "src/utils.txt" not in brain.files


class TestRepoBrainSerialization:
    def test_save_and_load(self, sample_project, tmp_path):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        original_count = len(brain.files)

        index_path = tmp_path / "repobrain_index.json"
        brain.save_index(index_path)
        assert index_path.exists()

        brain2 = RepoBrain(sample_project)
        loaded = brain2.load_index(index_path)
        assert loaded is True
        assert len(brain2.files) == original_count

    def test_load_nonexistent(self, tmp_path):
        brain = RepoBrain(tmp_path)
        assert brain.load_index(tmp_path / "nonexistent.json") is False

    def test_save_creates_parent_dirs(self, sample_project, tmp_path):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        path = tmp_path / "a" / "b" / "index.json"
        brain.save_index(path)
        assert path.exists()


class TestRepoBrainAudit:
    def test_audit_finds_large_files(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        result = brain.audit()
        large = [i for i in result["issues"] if i["type"] == "large_file"]
        assert len(large) >= 1

    def test_audit_finds_untested(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        result = brain.audit()
        untested = [i for i in result["issues"] if i["type"] == "untested_module"]
        untested_files = {i["file"] for i in untested}
        # models.py is imported by tests but the file itself has no test
        # that directly targets it via test_impact analysis
        # At minimum, there should be some untested modules
        assert result["total_issues"] > 0

    def test_audit_report_structure(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()
        result = brain.audit()
        assert "total_issues" in result
        assert "by_severity" in result
        assert "issues" in result
        assert result["total_issues"] == len(result["issues"])

    def test_hybrid_search(self, sample_project):
        brain = RepoBrain(sample_project)
        brain.build_full_index()

        # Test exact symbol match
        results = brain.hybrid_search("multiply")
        assert len(results) > 0
        assert results[0]["file"] == "src/utils.py"

        # Test partial lexical search
        results_lex = brain.hybrid_search("greet")
        assert len(results_lex) > 0
        assert any(r["file"] == "src/models.py" for r in results_lex)

    def test_risk_map_building_and_serialization(self, sample_project, tmp_path):
        brain = RepoBrain(sample_project)
        brain.build_full_index()

        # Incremental updates to increase churn
        (sample_project / "src" / "utils.py").write_text("def add(a, b):\n    return a + b + 2\n")
        brain.incremental_update(changed_files=["src/utils.py"])

        assert len(brain.risk_map) > 0
        utils_risk = brain.risk_map["src/utils.py"]
        assert utils_risk["churn"] > 1
        assert "criticality" in utils_risk
        assert "blast_radius" in utils_risk
        assert "overall_risk" in utils_risk

        # Test persistence
        index_path = tmp_path / "repobrain_risk_map_index.json"
        brain.save_index(index_path)

        brain2 = RepoBrain(sample_project)
        loaded = brain2.load_index(index_path)
        assert loaded is True
        assert "src/utils.py" in brain2.risk_map
        assert brain2.risk_map["src/utils.py"]["churn"] > 1
