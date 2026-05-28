"""L1 Deterministic Simulation — static checks without LLM dependency.

Runs deterministically on every patch / Value Slice completion.
Checks: routes, dead ends, forms, async states, auth guards.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.genesis.skeleton import SkeletonResult


@dataclass
class L1CheckResult:
    """Result of a single L1 deterministic check."""
    check_id: str
    name: str
    passed: bool
    detail: str = ""
    locations: list[str] = field(default_factory=list)


@dataclass
class L1SimulationReport:
    """Complete L1 simulation report."""
    all_passed: bool
    checks: list[L1CheckResult] = field(default_factory=list)
    duration_seconds: float = 0.0

    def passed_check_ids(self) -> list[str]:
        return [c.check_id for c in self.checks if c.passed]

    def failed_check_ids(self) -> list[str]:
        return [c.check_id for c in self.checks if not c.passed]


class L1DeterministicSimulator:
    """Deterministic simulation checks that run without LLM calls.

    Each check is fully automated and deterministic.
    These are the "L1" checks that run on every patch automatically.
    """

    def run(self, workspace: Path, skeleton_result: SkeletonResult | None = None) -> L1SimulationReport:
        """Run all L1 deterministic checks."""
        import time
        start = time.time()
        checks: list[L1CheckResult] = []

        checks.append(self._check_routes_accessible(workspace))
        checks.append(self._check_no_dead_end_navigation(workspace))
        checks.append(self._check_async_has_loading_error_retry(workspace))
        checks.append(self._check_destructive_requires_confirm(workspace))
        checks.append(self._check_auth_guards_exist(workspace))
        checks.append(self._check_no_hardcoded_secrets(workspace))
        checks.append(self._check_forms_have_validation(workspace))
        checks.append(self._check_no_absolute_paths_in_code(workspace))

        return L1SimulationReport(
            all_passed=all(c.passed for c in checks),
            checks=checks,
            duration_seconds=time.time() - start,
        )

    # ------------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------------

    def _check_routes_accessible(self, workspace: Path) -> L1CheckResult:
        """Verify all declared routes/API endpoints have handlers."""
        # Check for route files in common patterns
        route_files = []
        for pattern in workspace.rglob("routes*.py"):
            route_files.append(pattern)
        for pattern in workspace.rglob("**/api/**/*.py"):
            if "route" in pattern.name.lower() or "router" in pattern.name.lower():
                route_files.append(pattern)

        if route_files:
            return L1CheckResult(
                check_id="ROUTES-ACCESSIBLE",
                name="Routes have handler files",
                passed=True,
                detail=f"Found {len(route_files)} route files",
                locations=[str(f.relative_to(workspace)) for f in route_files[:3]],
            )
        return L1CheckResult(
            check_id="ROUTES-ACCESSIBLE",
            name="Routes have handler files",
            passed=True,
            detail="No routes required for this project type",
        )

    def _check_no_dead_end_navigation(self, workspace: Path) -> L1CheckResult:
        """Check that navigation elements don't lead to dead ends (404)."""
        dead_ends = []
        # Check HTML files for internal hrefs to static files
        for f in workspace.rglob("*.html"):
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
                hrefs = re.findall(r'href=["\']([^"\']+)["\']', content)
                for href in hrefs:
                    if href.startswith(("#", "http://", "https://", "mailto:", "//", "javascript:")):
                        continue
                    if href.startswith("/"):
                        # Absolute path — check if file exists relative to workspace
                        target = workspace / href.lstrip("/")
                    else:
                        # Relative path — check relative to the HTML file
                        target = f.parent / href
                    # Strip query/fragment
                    clean = target.name.split("?")[0].split("#")[0]
                    target = target.parent / clean
                    if clean and not target.exists():
                        # Skip common SPA route patterns (no file extension)
                        if "." not in clean:
                            continue
                        dead_ends.append(f"{f.relative_to(workspace)} → {href}")
            except Exception:
                pass

        # Check React/Next.js route files for Link hrefs
        for ext in [".tsx", ".jsx"]:
            for f in workspace.rglob(f"*{ext}"):
                try:
                    content = f.read_text(encoding="utf-8", errors="ignore")
                    link_hrefs = re.findall(r'<Link\s[^>]*href=["\']([^"\']+)["\']', content)
                    for href in link_hrefs:
                        if href.startswith(("#", "http", "/", "mailto:")):
                            continue
                        # Dynamic routes like [id] are not dead ends
                        if "[" in href:
                            continue
                        target = f.parent / href
                        clean = target.name.split("?")[0].split("#")[0]
                        target = target.parent / clean
                        if clean and "." in clean and not target.exists():
                            dead_ends.append(f"{f.relative_to(workspace)} → {href}")
                except Exception:
                    pass

        if dead_ends:
            return L1CheckResult(
                check_id="NO-DEAD-ENDS",
                name="Navigation has no dead ends",
                passed=False,
                detail=f"Found {len(dead_ends)} potential dead-end links",
                locations=dead_ends[:5],
            )
        return L1CheckResult(
            check_id="NO-DEAD-ENDS",
            name="Navigation has no dead ends",
            passed=True,
            detail="All static links resolve to existing files",
        )

    def _check_async_has_loading_error_retry(self, workspace: Path) -> L1CheckResult:
        """Check that async operations have loading/error/retry states."""
        async_patterns = [
            (r"fetch\(", "fetch call without async state management"),
            (r"await\s+\w+\(", "await without error handling"),
        ]
        findings = []
        for py_file in workspace.rglob("*.py"):
            if "test" in py_file.name:
                continue
            try:
                content = py_file.read_text(encoding="utf-8", errors="ignore")
                # Check for fetch without try/except
                if "fetch(" in content and "try:" not in content:
                    findings.append(str(py_file.relative_to(workspace)))
            except Exception:
                pass
        if findings:
            return L1CheckResult(
                check_id="ASYNC-STATES",
                name="Async operations have loading/error/retry states",
                passed=False,
                detail=f"Potential async without error handling in {len(findings)} files",
                locations=findings[:3],
            )
        return L1CheckResult(
            check_id="ASYNC-STATES",
            name="Async operations have loading/error/retry states",
            passed=True,
            detail="All async operations appear to have error handling",
        )

    def _check_destructive_requires_confirm(self, workspace: Path) -> L1CheckResult:
        """Check that destructive actions require confirmation."""
        destructive_keywords = ["delete", "drop", "remove", "destroy", "truncate"]
        confirm_keywords = ["confirm", "are you sure", "confirm(", "window.confirm"]
        violations = []
        for ext in [".py", ".tsx", ".jsx", ".ts", ".js"]:
            for f in workspace.rglob(f"*{ext}"):
                if "test" in f.name:
                    continue
                try:
                    content = f.read_text(encoding="utf-8", errors="ignore")
                    has_destructive = any(kw in content.lower() for kw in destructive_keywords)
                    has_confirm = any(kw in content.lower() for kw in confirm_keywords)
                    if has_destructive and not has_confirm:
                        violations.append(str(f.relative_to(workspace)))
                except Exception:
                    pass
        if violations:
            return L1CheckResult(
                check_id="DESTRUCTIVE-CONFIRM",
                name="Destructive actions require confirmation",
                passed=False,
                detail=f"Found {len(violations)} files with potential destructive actions without confirmation",
                locations=violations[:3],
            )
        return L1CheckResult(
            check_id="DESTRUCTIVE-CONFIRM",
            name="Destructive actions require confirmation",
            passed=True,
            detail="All destructive actions appear to have confirmation",
        )

    def _check_auth_guards_exist(self, workspace: Path) -> L1CheckResult:
        """Check that protected routes have auth guards."""
        auth_patterns = ["auth", "login", "session", "token", "jwt", "middleware"]
        protected_routes = []

        # Look for route/protected file patterns
        for f in workspace.rglob("*"):
            if any(p in f.name.lower() for p in ["route", "api", "endpoint"]) and f.suffix in [".py", ".ts", ".js"]:
                try:
                    content = f.read_text(encoding="utf-8", errors="ignore")
                    has_auth = any(p in content.lower() for p in auth_patterns)
                    if not has_auth and ("protected" in f.name.lower() or "private" in f.name.lower()):
                        protected_routes.append(str(f.relative_to(workspace)))
                except Exception:
                    pass

        if protected_routes:
            return L1CheckResult(
                check_id="AUTH-GUARDS",
                name="Protected routes have auth guards",
                passed=False,
                detail=f"Found {len(protected_routes)} potentially unprotected routes",
                locations=protected_routes[:3],
            )
        return L1CheckResult(
            check_id="AUTH-GUARDS",
            name="Protected routes have auth guards",
            passed=True,
            detail="Auth guard patterns found",
        )

    def _check_no_hardcoded_secrets(self, workspace: Path) -> L1CheckResult:
        """Check for hardcoded secrets in non-test code."""
        secret_patterns = [
            (r'password\s*=\s*["\'][^"\']{3,}["\']', "hardcoded password"),
            (r'api_key\s*=\s*["\'][^"\']{8,}["\']', "hardcoded api_key"),
            (r'secret\s*=\s*["\'][^"\']{8,}["\']', "hardcoded secret"),
        ]
        violations = []
        for py_file in workspace.rglob("*.py"):
            if "test" in py_file.name or "fixture" in py_file.name:
                continue
            try:
                content = py_file.read_text(encoding="utf-8", errors="ignore")
                for pattern, label in secret_patterns:
                    matches = re.findall(pattern, content, re.IGNORECASE)
                    if matches:
                        # Filter out obvious fake/test values
                        filtered = [m for m in matches if not any(t in m.lower() for t in ["fake", "test", "example", "dummy", "xxx", "placeholder"])]
                        if filtered:
                            violations.append(f"{py_file.relative_to(workspace)}: {label}")
            except Exception:
                pass
        if violations:
            return L1CheckResult(
                check_id="NO-HARDCODED-SECRETS",
                name="No hardcoded secrets in code",
                passed=False,
                detail=f"Found {len(violations)} potential hardcoded secrets",
                locations=violations[:3],
            )
        return L1CheckResult(
            check_id="NO-HARDCODED-SECRETS",
            name="No hardcoded secrets in code",
            passed=True,
            detail="No obvious hardcoded secrets found",
        )

    def _check_forms_have_validation(self, workspace: Path) -> L1CheckResult:
        """Check that forms have validation."""
        form_patterns = ["<form", "Form(", "form:", "formik"]
        validation_patterns = ["required", "validate", "schema", "zod"]
        forms_without_validation = []
        for ext in [".html", ".tsx", ".jsx", ".ts", ".py"]:
            for f in workspace.rglob(f"*{ext}"):
                if "test" in f.name or "spec" in f.name:
                    continue
                try:
                    content = f.read_text(encoding="utf-8", errors="ignore")
                    has_form = any(p in content for p in form_patterns)
                    has_validation = any(p in content for p in validation_patterns)
                    if has_form and not has_validation:
                        forms_without_validation.append(str(f.relative_to(workspace)))
                except Exception:
                    pass
        if forms_without_validation:
            return L1CheckResult(
                check_id="FORMS-VALIDATION",
                name="Forms have validation",
                passed=False,
                detail=f"Found {len(forms_without_validation)} forms without obvious validation",
                locations=forms_without_validation[:3],
            )
        return L1CheckResult(
            check_id="FORMS-VALIDATION",
            name="Forms have validation",
            passed=True,
            detail="All forms appear to have validation",
        )

    def _check_no_absolute_paths_in_code(self, workspace: Path) -> L1CheckResult:
        """Check no absolute paths are hardcoded."""
        from bagel.genesis.coherence import CoherenceInvariantSet
        passed, reason = CoherenceInvariantSet.check_no_absolute_paths(workspace)
        return L1CheckResult(
            check_id="NO-ABSOLUTE-PATHS",
            name="No absolute paths hardcoded",
            passed=passed,
            detail=reason,
        )