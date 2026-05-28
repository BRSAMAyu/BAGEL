"""ExplorationOrchestrator — multi-round parallel codebase exploration for Sentinel missions.

Performs static analysis to build call graphs, dependency maps, and identify
attack surfaces. No LLM calls — uses regex and AST-based heuristics only.
"""
from __future__ import annotations

import ast
import re
import time
from dataclasses import dataclass, field
from glob import glob
from pathlib import Path


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class ExplorationFinding:
    """A single finding discovered during exploration."""

    file_path: str
    category: str  # security | concurrency | complexity | dependency
    severity: str  # critical | high | medium | low
    description: str
    line_number: int = 0


@dataclass
class ExplorationReport:
    """Aggregated report from a full exploration run."""

    findings: list[ExplorationFinding] = field(default_factory=list)
    files_explored: int = 0
    rounds_completed: int = 0
    duration_seconds: float = 0.0
    entry_points: list[str] = field(default_factory=list)
    dependency_map: dict[str, list[str]] = field(default_factory=dict)

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "critical")

    @property
    def high_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "high")


# ---------------------------------------------------------------------------
# Security pattern definitions
# ---------------------------------------------------------------------------

# Each tuple: (compiled regex, category, severity, description template)
_SECURITY_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    # Hardcoded secrets
    (
        re.compile(r"""(?i)(password|passwd|secret|api_key|apikey|token|auth_key)\s*[:=]\s*['""][^'""]{4,}['"]"""),
        "security",
        "critical",
        "Potential hardcoded secret: {match}",
    ),
    # SQL injection risk — raw string formatting in SQL
    (
        re.compile(r"""(execute|cursor\.execute)\s*\(\s*f?['"].*\{.*\}.*['"]"""),
        "security",
        "critical",
        "Potential SQL injection via string formatting: {match}",
    ),
    # eval / exec usage
    (
        re.compile(r"""\b(eval|exec)\s*\("""),
        "security",
        "critical",
        "Dangerous built-in usage: {match}",
    ),
    # pickle.loads on untrusted data
    (
        re.compile(r"""pickle\.loads?\("""),
        "security",
        "high",
        "pickle deserialization may be unsafe: {match}",
    ),
    # subprocess with shell=True
    (
        re.compile(r"""subprocess\.\w+\(.*shell\s*=\s*True"""),
        "security",
        "high",
        "subprocess with shell=True can be dangerous: {match}",
    ),
    # yaml.load without SafeLoader
    (
        re.compile(r"""yaml\.load\s*\("""),
        "security",
        "high",
        "yaml.load without SafeLoader may be unsafe: {match}",
    ),
    # assert in production code (not tests)
    (
        re.compile(r"""^\s*assert\s+"""),
        "security",
        "medium",
        "assert statement can be stripped with -O: {match}",
    ),
    # bare except
    (
        re.compile(r"""^\s*except\s*:"""),
        "security",
        "medium",
        "Bare except catches all exceptions including KeyboardInterrupt: {match}",
    ),
    # broad except Exception
    (
        re.compile(r"""^\s*except\s+Exception\s*:"""),
        "security",
        "low",
        "Broad exception handler may hide errors: {match}",
    ),
    # TODO / FIXME with security implications
    (
        re.compile(r"""#\s*(TODO|FIXME)\s*(security|hack|vuln)"""),
        "security",
        "medium",
        "Security-related TODO/FIXME: {match}",
    ),
    # os.system usage
    (
        re.compile(r"""\bos\.system\s*\("""),
        "security",
        "high",
        "os.system is potentially unsafe, prefer subprocess: {match}",
    ),
]

# Concurrency patterns
_CONCURRENCY_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (
        re.compile(r"""threading\.(Lock|RLock|Semaphore|Event|Condition)\s*\("""),
        "concurrency",
        "medium",
        "Thread synchronization primitive: {match}",
    ),
    (
        re.compile(r"""asyncio\.(Lock|Semaphore|Event|Condition)\s*\("""),
        "concurrency",
        "medium",
        "Async synchronization primitive: {match}",
    ),
    (
        re.compile(r"""\.acquire\s*\(\s\)"""),
        "concurrency",
        "high",
        "Lock acquire without visible release: {match}",
    ),
    (
        re.compile(r"""race.?condition|dead.?lock|thread.?safe"""),
        "concurrency",
        "medium",
        "Concurrency-related comment: {match}",
    ),
]

# Complexity patterns
_COMPLEXITY_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (
        re.compile(r"""^(\s*)if\s+.*:\s*$"""),
        "complexity",
        "low",
        "Deep nesting may increase cyclomatic complexity",
    ),
]

# Entry-point patterns for routes / CLI
_FASTAPI_ROUTE = re.compile(r"""@(?:app|router)\.(get|post|put|delete|patch|head|options)\s*\(["'](.+?)["']""")
_FLASK_ROUTE = re.compile(r"""@app\.route\s*\(["'](.+?)["']""")
_CLICK_CMD = re.compile(r"""@click\.command\s*\(|@click\.group\s*\(""")
_TYPER_CMD = re.compile(r"""app\s*=\s*typer\.Typer|typer\.run\s*\(""")
_ARGPARSE = re.compile(r"""argparse\.ArgumentParser\s*\(""")
_SETUPTOOLS_ENTRY = re.compile(r"""entry_points\s*=\s*\{""")


# ---------------------------------------------------------------------------
# Directories to exclude from exploration
# ---------------------------------------------------------------------------

_EXCLUDED_DIRS: frozenset[str] = frozenset({
    "__pycache__", ".git", "node_modules", ".venv", "venv",
    ".tox", ".mypy_cache", ".pytest_cache", "dist", "build",
    ".eggs", ".hg", ".svn",
})


# ---------------------------------------------------------------------------
# File classifier
# ---------------------------------------------------------------------------

def _path_parts(path: Path) -> tuple[str, ...]:
    """Return the parts of a path relative to its exploration root."""
    return path.parts


class ExplorationOrchestrator:
    """Multi-round parallel codebase exploration for Sentinel (security audit) missions.

    Performs static analysis across multiple rounds:
      - Round 1: File classification + dependency extraction
      - Round 2: Security pattern scanning on prioritized files
      - Round 3: Entry-point identification
      - Round 4+: Concurrency + complexity analysis

    No LLM calls — pure regex and AST heuristics.
    """

    def __init__(
        self,
        workspace: Path,
        scope_glob: str = "**/*.py",
        max_agents: int = 3,
        max_rounds: int = 4,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.scope_glob = scope_glob
        self.max_agents = max_agents
        self.max_rounds = max_rounds

        # Accumulated state across rounds
        self._files: list[Path] = []
        self._dependency_map: dict[str, list[str]] = {}
        self._entry_points: list[str] = []
        self._findings: list[ExplorationFinding] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self) -> ExplorationReport:
        """Execute all exploration rounds and return the aggregated report."""
        start = time.monotonic()

        # Discover files
        self._discover_files()

        # Run rounds
        for round_num in range(1, self.max_rounds + 1):
            round_findings = self._scan_round(round_num)
            self._findings.extend(round_findings)

        duration = time.monotonic() - start

        return ExplorationReport(
            findings=list(self._findings),
            files_explored=len(self._files),
            rounds_completed=self.max_rounds,
            duration_seconds=round(duration, 3),
            entry_points=list(self._entry_points),
            dependency_map=dict(self._dependency_map),
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _discover_files(self) -> None:
        """Glob for files, excluding known non-code directories."""
        pattern = str(self.workspace / self.scope_glob)
        raw = glob(pattern, recursive=True)

        paths: list[Path] = []
        for raw_path in raw:
            p = Path(raw_path)
            # Skip excluded directories
            if any(part in _EXCLUDED_DIRS for part in p.parts):
                continue
            # Skip binary / very large files (>200 KB)
            try:
                if p.stat().st_size > 200_000:
                    continue
            except OSError:
                continue
            paths.append(p)

        # Sort by classification priority: core/api first, then config, etc.
        priority_order = {"core": 0, "api": 1, "config": 2, "test": 3, "dependency": 4, "other": 5}
        paths.sort(key=lambda p: priority_order.get(self._classify_file(p), 5))
        self._files = paths

    def _scan_round(self, round_num: int) -> list[ExplorationFinding]:
        """Execute a single exploration round.

        Rounds focus on different aspects:
          1 — Dependency extraction + file classification
          2 — Security pattern scanning (core/api first)
          3 — Entry-point identification
          4+ — Concurrency + complexity analysis
        """
        findings: list[ExplorationFinding] = []

        if round_num == 1:
            # Build dependency map
            for path in self._files:
                rel = self._relative(path)
                imports = self._extract_imports(path)
                if imports:
                    self._dependency_map[rel] = imports

        elif round_num == 2:
            # Security patterns — prioritize core and api files
            for path in self._files:
                category = self._classify_file(path)
                if category in ("core", "api"):
                    findings.extend(self._scan_file_patterns(path, _SECURITY_PATTERNS))

            # Then scan remaining files (up to a reasonable budget)
            remaining = [p for p in self._files if self._classify_file(p) not in ("core", "api")]
            for path in remaining[:200]:
                findings.extend(self._scan_file_patterns(path, _SECURITY_PATTERNS))

        elif round_num == 3:
            # Entry-point identification
            self._entry_points = self._identify_entry_points(self.workspace)

        elif round_num >= 4:
            # Concurrency + complexity
            for path in self._files:
                findings.extend(self._scan_file_patterns(path, _CONCURRENCY_PATTERNS))
                findings.extend(self._scan_file_patterns(path, _COMPLEXITY_PATTERNS))

        return findings

    # ------------------------------------------------------------------
    # File classification
    # ------------------------------------------------------------------

    def _classify_file(self, path: Path) -> str:
        """Classify a file into a category for prioritization.

        Returns one of: "core", "api", "config", "test", "dependency", "other".
        """
        rel = self._relative(path).lower()
        parts = path.parts
        name = path.name.lower()

        # Test files
        if name.startswith("test_") or name.endswith("_test.py") or "test" in parts:
            return "test"

        # Config files
        if name in (
            "settings.py", "config.py", "conf.py", "conftest.py",
            "setup.py", "pyproject.toml", "setup.cfg", "tox.ini",
        ) or "config" in rel or "settings" in rel:
            return "config"

        # API / route files
        if any(
            kw in rel
            for kw in ("api/", "routes/", "views/", "endpoints/", "router", "controller")
        ) or name in ("api.py", "routes.py", "views.py", "app.py", "main.py"):
            return "api"

        # Core logic files
        if any(
            kw in rel
            for kw in ("core/", "domain/", "model/", "models/", "service/", "engine/", "logic/")
        ) or name in ("models.py", "service.py", "engine.py"):
            return "core"

        # Dependency / vendor / third-party
        if any(kw in rel for kw in ("vendor/", "third_party/", "external/", "site-packages/")):
            return "dependency"

        return "other"

    # ------------------------------------------------------------------
    # Import extraction
    # ------------------------------------------------------------------

    def _extract_imports(self, path: Path) -> list[str]:
        """Extract import dependencies from a Python file.

        Uses AST parsing for reliable extraction. Returns a list of
        top-level module names imported.
        """
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []

        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            # Fall back to regex for files with syntax errors
            return self._extract_imports_regex(source)

        modules: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    modules.append(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    modules.append(node.module.split(".")[0])

        # Deduplicate while preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for m in modules:
            if m not in seen:
                seen.add(m)
                unique.append(m)

        return unique

    @staticmethod
    def _extract_imports_regex(source: str) -> list[str]:
        """Fallback import extraction using regex for files with syntax errors."""
        modules: list[str] = []
        pattern = re.compile(r"""^\s*(?:from|import)\s+([a-zA-Z_]\w*)""", re.MULTILINE)
        for m in pattern.findall(source):
            if m not in modules:
                modules.append(m)
        return modules

    # ------------------------------------------------------------------
    # Entry-point identification
    # ------------------------------------------------------------------

    def _identify_entry_points(self, workspace: Path) -> list[str]:
        """Find API routes, CLI entry points, and other attack-surface entry points."""
        entry_points: list[str] = []

        for path in self._files:
            try:
                source = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            rel = self._relative(path)

            # FastAPI routes
            for m in _FASTAPI_ROUTE.finditer(source):
                method = m.group(1).upper()
                route_path = m.group(2)
                entry_points.append(f"{method} {route_path} ({rel})")

            # Flask routes
            for m in _FLASK_ROUTE.finditer(source):
                route_path = m.group(1)
                entry_points.append(f"FLASK {route_path} ({rel})")

            # Click CLI
            if _CLICK_CMD.search(source):
                entry_points.append(f"CLI(click) ({rel})")

            # Typer
            if _TYPER_CMD.search(source):
                entry_points.append(f"CLI(typer) ({rel})")

            # argparse
            if _ARGPARSE.search(source):
                entry_points.append(f"CLI(argparse) ({rel})")

            # setuptools entry_points
            if _SETUPTOOLS_ENTRY.search(source):
                entry_points.append(f"SETUPTOOLS ({rel})")

        return entry_points

    # ------------------------------------------------------------------
    # Pattern scanning
    # ------------------------------------------------------------------

    def _scan_file_patterns(
        self,
        path: Path,
        patterns: list[tuple[re.Pattern[str], str, str, str]],
    ) -> list[ExplorationFinding]:
        """Scan a single file against a list of (regex, category, severity, desc) patterns."""
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []

        rel = self._relative(path)
        lines = source.splitlines()
        findings: list[ExplorationFinding] = []

        for pattern, category, severity, desc_template in patterns:
            for line_idx, line in enumerate(lines, start=1):
                m = pattern.search(line)
                if m:
                    desc = desc_template.format(match=m.group(0).strip())
                    # Skip findings in test files for non-critical patterns
                    if self._classify_file(path) == "test" and severity in ("low", "medium"):
                        continue
                    findings.append(
                        ExplorationFinding(
                            file_path=rel,
                            category=category,
                            severity=severity,
                            description=desc,
                            line_number=line_idx,
                        )
                    )

        return findings

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    def _relative(self, path: Path) -> str:
        """Return a string path relative to the workspace root."""
        try:
            return str(path.relative_to(self.workspace))
        except ValueError:
            return str(path)
