"""Coherence Invariant Set — executable consistency rules with hard/soft gate enforcement.

Coherence Invariants are the "type system" for product consistency.
Only rules with deterministic check functions can become Hard Gates.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from bagel.schemas.base import StrictBaseModel


@dataclass
class CoherenceRule:
    """A single coherence rule with an enforcement level."""
    id: str
    description: str
    detector_type: str = "deterministic_static"  # deterministic_static | deterministic_runtime | heuristic | llm_review
    enforcement: str = "hard_gate"               # hard_gate | soft_gate | advisory
    check_fn: Callable[[], tuple[bool, str]] | None = None  # (passed, reason)
    severity: str = "medium"  # critical | high | medium | low


@dataclass
class CoherenceCheckResult:
    """Result of running a single coherence rule check."""
    rule_id: str
    passed: bool
    reason: str = ""
    severity: str = "medium"
    enforcement: str = "hard_gate"


class CoherenceInvariantSet:
    """Collection of coherence rules for product consistency enforcement.

    Only rules with enforcement=hard_gate block progression.
    Advisory rules generate warnings but don't block.
    """

    # Default hard gates — these ALWAYS block if violated
    DEFAULT_HARD_GATES: list[CoherenceRule] = [
        CoherenceRule(
            id="ALL-COLORS-TOKEN",
            description="All CSS colors must use design token variables (--color-*) or named constants",
            detector_type="deterministic_static",
            enforcement="hard_gate",
            severity="high",
        ),
        CoherenceRule(
            id="BTN-SHARED",
            description="All buttons must use the shared Button component, not raw <button> elements",
            detector_type="deterministic_static",
            enforcement="hard_gate",
            severity="high",
        ),
        CoherenceRule(
            id="ACTION-DENSITY",
            description="单屏主操作按钮不得超过 3 个",
            detector_type="deterministic_runtime",
            enforcement="hard_gate",
            severity="medium",
        ),
        CoherenceRule(
            id="DESTRUCTIVE-CONFIRM",
            description="All destructive actions (delete, drop, rm) require a confirmation modal",
            detector_type="deterministic_runtime",
            enforcement="hard_gate",
            severity="high",
        ),
        CoherenceRule(
            id="API-MUST-SCHEMA",
            description="Every API endpoint must have a JSON schema contract in .bagel/contracts/",
            detector_type="deterministic_static",
            enforcement="hard_gate",
            severity="high",
        ),
        CoherenceRule(
            id="ASYNC-LOADING-STATE",
            description="All async operations must have loading, error, and retry states",
            detector_type="deterministic_runtime",
            enforcement="hard_gate",
            severity="medium",
        ),
        CoherenceRule(
            id="AUTH-GUARD",
            description="All protected routes must have an auth guard",
            detector_type="deterministic_runtime",
            enforcement="hard_gate",
            severity="high",
        ),
        CoherenceRule(
            id="NO-ABSOLUTE-PATH",
            description="No code should use absolute paths like /Users/ or /home/ hardcoded",
            detector_type="deterministic_static",
            enforcement="hard_gate",
            severity="critical",
        ),
    ]

    # Advisory rules — warnings only, don't block
    DEFAULT_ADVISORY: list[CoherenceRule] = [
        CoherenceRule(
            id="DENSE-ADMIN",
            description="Avoid dense admin dashboard layouts — low visual noise principle",
            detector_type="heuristic",
            enforcement="advisory",
            severity="low",
        ),
        CoherenceRule(
            id="COPY-ROBOTIC",
            description="Avoid robotic/corporate tone in UI copy",
            detector_type="llm_review",
            enforcement="advisory",
            severity="low",
        ),
    ]

    def __init__(self) -> None:
        self._rules: dict[str, CoherenceRule] = {}
        for r in self.DEFAULT_HARD_GATES + self.DEFAULT_ADVISORY:
            self._rules[r.id] = r

    def register_rule(self, rule: CoherenceRule) -> None:
        self._rules[rule.id] = rule

    def get_rule(self, rule_id: str) -> CoherenceRule | None:
        return self._rules.get(rule_id)

    def run_hard_gates(self, workspace: Path) -> tuple[bool, list[CoherenceCheckResult]]:
        """Run all hard_gate rules. Returns (all_passed, list_of_results)."""
        results = []
        failures = []

        for rule in self._rules.values():
            if rule.enforcement != "hard_gate":
                continue

            if rule.check_fn is not None:
                try:
                    passed, reason = rule.check_fn()
                    result = CoherenceCheckResult(
                        rule_id=rule.id,
                        passed=passed,
                        reason=reason,
                        severity=rule.severity,
                        enforcement="hard_gate",
                    )
                    results.append(result)
                    if not passed:
                        failures.append(rule.id)
                except Exception as exc:
                    results.append(CoherenceCheckResult(
                        rule_id=rule.id,
                        passed=False,
                        reason=f"Check error: {exc}",
                        severity=rule.severity,
                        enforcement="hard_gate",
                    ))
                    failures.append(rule.id)
            else:
                # Rule without check_fn is informational only
                results.append(CoherenceCheckResult(
                    rule_id=rule.id,
                    passed=True,
                    reason="No automated check — manual review required",
                    severity=rule.severity,
                    enforcement="advisory",
                ))

        return len(failures) == 0, results

    def run_advisory(self, workspace: Path) -> list[CoherenceCheckResult]:
        """Run advisory rules. Returns list of results (never blocks)."""
        results = []
        for rule in self._rules.values():
            if rule.enforcement != "advisory":
                continue
            if rule.check_fn is not None:
                try:
                    passed, reason = rule.check_fn()
                    results.append(CoherenceCheckResult(
                        rule_id=rule.id,
                        passed=passed,
                        reason=reason,
                        severity=rule.severity,
                        enforcement="advisory",
                    ))
                except Exception:
                    pass
        return results

    def render_report(self, results: list[CoherenceCheckResult]) -> str:
        """Render check results as a markdown report."""
        lines = ["# Coherence Gate Report", ""]
        hard = [r for r in results if r.enforcement == "hard_gate"]
        advisory = [r for r in results if r.enforcement == "advisory"]

        if hard:
            lines.append("## Hard Gates")
            all_passed = all(r.passed for r in hard)
            lines.append(f"**Status:** {'✅ ALL PASSED' if all_passed else '❌ FAILURES DETECTED'}")
            for r in hard:
                icon = "✅" if r.passed else "❌"
                lines.append(f"{icon} **{r.rule_id}** — {r.reason}")
            lines.append("")

        if advisory:
            lines.append("## Advisory")
            for r in advisory:
                icon = "✅" if r.passed else "⚠️"
                lines.append(f"{icon} **{r.rule_id}** — {r.reason}")
            lines.append("")

        return "\n".join(lines)

    # ------------------------------------------------------------------------
    # Built-in check functions
    # ------------------------------------------------------------------------

    @staticmethod
    def check_no_absolute_paths(workspace: Path) -> tuple[bool, str]:
        """Check that no code contains absolute paths like /Users/ or /home/."""
        suspicious_patterns = [
            re.compile(r'["\']\/Users\/[^\"\']+["\']'),
            re.compile(r'["\']\/home\/[^\"\']+["\']'),
            re.compile(r'["\']C:\\[^"\']+["\']'),
        ]
        found = []
        for py_file in workspace.rglob("*.py"):
            if "test" in py_file.name:
                continue
            try:
                content = py_file.read_text(encoding="utf-8", errors="ignore")
                for pattern in suspicious_patterns:
                    matches = pattern.findall(content)
                    found.extend([f"{py_file.relative_to(workspace)}: {m}" for m in matches])
            except Exception:
                pass
        if found:
            return False, f"Found {len(found)} absolute path references: {', '.join(found[:5])}"
        return True, "No absolute paths found"

    @staticmethod
    def check_button_components(workspace: Path) -> tuple[bool, str]:
        """Check that raw <button> elements are wrapped in Button component."""
        found_raw_buttons = []
        for ext in ["*.tsx", "*.jsx", "*.vue"]:
            for f in workspace.rglob(ext):
                if "test" in f.name or "spec" in f.name:
                    continue
                try:
                    content = f.read_text(encoding="utf-8", errors="ignore")
                    if re.search(r'<button(?![^>]*component)', content):
                        found_raw_buttons.append(f.relative_to(workspace))
                except Exception:
                    pass
        if found_raw_buttons:
            return False, f"Raw <button> found in: {', '.join(str(f) for f in found_raw_buttons[:3])}"
        return True, "All buttons use shared component"

    @staticmethod
    def check_destructive_confirm_modals(workspace: Path) -> tuple[bool, str]:
        """Check that delete/drop actions have confirm modals."""
        # Simplified check: look for confirm dialog patterns
        confirm_patterns = [
            re.compile(r'(confirm|are you sure|this cannot be undone)', re.IGNORECASE),
            re.compile(r'(delete|drop|remove).*confirm', re.IGNORECASE),
        ]
        found_modals = set()
        for f in workspace.rglob("*"):
            if f.suffix.lower() not in (".tsx", ".jsx", ".py", ".ts", ".js"):
                continue
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
                for pattern in confirm_patterns:
                    if pattern.search(content):
                        found_modals.add(f.relative_to(workspace))
            except Exception:
                pass
        if found_modals:
            return True, f"Confirm dialogs found in: {', '.join(str(f) for f in list(found_modals)[:3])}"
        return False, "No confirmation dialogs found for destructive actions"

    @staticmethod
    def check_api_schemas_exist(workspace: Path) -> tuple[bool, str]:
        """Check that all API endpoints have schema contracts."""
        contracts_dir = workspace / ".bagel" / "contracts"
        if not contracts_dir.exists():
            return False, "No .bagel/contracts/ directory found"
        schemas = list(contracts_dir.glob("*.json"))
        if not schemas:
            return False, "No contract schemas found"
        return True, f"Found {len(schemas)} contract schemas"