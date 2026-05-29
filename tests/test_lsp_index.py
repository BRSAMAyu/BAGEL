"""Tests for Wave 5C: LSP Deep Integration + Code Index."""
from __future__ import annotations

import textwrap
from pathlib import Path

from bagel.lsp.manager import LSPManager, TreeSitterIndex, Location, SymbolInfo
from bagel.lsp.auto_detect import detect_languages, LanguageInfo
from bagel.aci.semantic_search import SemanticSearcher, TextSearchBackend, FileRelevance
from bagel.aci.context_budget import ContextBudget, ContextSnapshot


# --- TreeSitterIndex ---

def test_tree_sitter_index_build(tmp_path):
    (tmp_path / "example.py").write_text(textwrap.dedent("""\
        def hello(name: str) -> str:
            return f"Hello {name}"

        class Calculator:
            def add(self, a: int, b: int) -> int:
                return a + b
    """), encoding="utf-8")
    idx = TreeSitterIndex(tmp_path)
    idx.build()
    assert idx.symbol_count > 0


def test_tree_sitter_find_references(tmp_path):
    (tmp_path / "mod.py").write_text("def target_fn(): pass\n", encoding="utf-8")
    (tmp_path / "caller.py").write_text("from mod import target_fn\ntarget_fn()\n", encoding="utf-8")
    idx = TreeSitterIndex(tmp_path)
    idx.build()
    refs = idx.find_references("target_fn")
    assert len(refs) >= 2  # definition + usage


def test_tree_sitter_search(tmp_path):
    (tmp_path / "utils.py").write_text("def process_data(): pass\n", encoding="utf-8")
    idx = TreeSitterIndex(tmp_path)
    idx.build()
    results = idx.search("process")
    assert len(results) >= 1
    assert results[0].name == "process_data"


def test_tree_sitter_class_methods(tmp_path):
    (tmp_path / "cls.py").write_text(textwrap.dedent("""\
        class Foo:
            def bar(self): pass
            def baz(self): pass
    """), encoding="utf-8")
    idx = TreeSitterIndex(tmp_path)
    idx.build()
    syms = idx.get_file_symbols("cls.py")
    names = [s.name for s in syms]
    assert "Foo" in names
    assert "Foo.bar" in names
    assert "Foo.baz" in names


# --- Language Detection ---

def test_detect_python(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    langs = detect_languages(tmp_path)
    assert any(l.language == "python" for l in langs)


def test_detect_rust(tmp_path):
    (tmp_path / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
    langs = detect_languages(tmp_path)
    assert any(l.language == "rust" for l in langs)


def test_detect_typescript(tmp_path):
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    langs = detect_languages(tmp_path)
    assert any(l.language == "typescript" for l in langs)


def test_detect_fallback_extension(tmp_path):
    (tmp_path / "main.py").write_text("print('hello')\n", encoding="utf-8")
    langs = detect_languages(tmp_path)
    assert len(langs) >= 1


def test_detect_empty(tmp_path):
    langs = detect_languages(tmp_path)
    assert isinstance(langs, list)


# --- LSPManager ---

def test_lsp_manager_init(tmp_path):
    mgr = LSPManager(tmp_path)
    assert mgr.backend == "tree-sitter"
    assert not mgr.is_ready


def test_lsp_manager_detect(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    mgr = LSPManager(tmp_path)
    langs = mgr.detect_languages()
    assert "python" in langs


def test_lsp_manager_search(tmp_path):
    (tmp_path / "target.py").write_text("def find_user(): pass\n", encoding="utf-8")
    mgr = LSPManager(tmp_path)
    mgr.start_background()
    results = mgr.search("find_user")
    assert len(results) >= 1
    mgr.shutdown()


# --- SemanticSearch ---

def test_text_search_backend(tmp_path):
    (tmp_path / "auth.py").write_text("def authenticate(user, password): pass\n", encoding="utf-8")
    (tmp_path / "utils.py").write_text("def format_date(d): pass\n", encoding="utf-8")
    backend = TextSearchBackend()
    results = backend.search("authenticate user", tmp_path)
    assert len(results) >= 1
    assert any("auth" in r.path for r in results)


def test_semantic_searcher(tmp_path):
    (tmp_path / "auth.py").write_text("def login(user): pass\ndef logout(): pass\n", encoding="utf-8")
    searcher = SemanticSearcher(tmp_path)
    results = searcher.search("login", limit=5)
    assert isinstance(results, list)


def test_semantic_search_empty(tmp_path):
    searcher = SemanticSearcher(tmp_path)
    results = searcher.search("nonexistent query xyz")
    assert results == []


# --- ContextBudget ---

def test_context_budget_snapshot():
    budget = ContextBudget(total_budget=100_000)
    budget.set_l1_index("x" * 1000)
    budget.add_l2_file("main.py", "y" * 2000)
    budget.set_l3_history("z" * 4000, "w" * 1000)
    snap = budget.snapshot()
    assert snap.total_budget == 100_000
    assert snap.l1_tokens > 0
    assert snap.l2_tokens > 0
    assert snap.l3_tokens > 0
    assert snap.remaining > 0
    assert 0 < snap.utilization < 1


def test_context_budget_compress_threshold():
    budget = ContextBudget(total_budget=1000)
    budget.set_l3_history("x" * 5000)
    assert budget.should_compress()


def test_context_budget_pin():
    budget = ContextBudget()
    budget.pin_file("auth.py")
    budget.pin_file("utils.py")
    snap = budget.snapshot()
    assert "auth.py" in snap.pinned_files
    assert "utils.py" in snap.pinned_files


def test_context_budget_unpin():
    budget = ContextBudget()
    budget.pin_file("auth.py")
    budget.unpin_file("auth.py")
    assert "auth.py" not in budget.snapshot().pinned_files


def test_context_budget_remove_l2():
    budget = ContextBudget()
    budget.add_l2_file("a.py", "content")
    budget.remove_l2_file("a.py")
    assert budget.snapshot().l2_tokens == 0


def test_context_budget_to_dict():
    budget = ContextBudget()
    d = budget.snapshot().to_dict()
    assert "total_budget" in d
    assert "utilization" in d
    assert "remaining" in d
