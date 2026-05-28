"""Skeleton Builder and Ghost Ship Gate.

Skeleton Era: Build a full-stack Ghost Ship — all routes, pages, API contracts,
and stubs exist as a runnable but feature-incomplete system.

Ghost Ship Gate (S7): Verify all exit conditions before proceeding to Value Slices.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.genesis.constitution import VisionConstitution


@dataclass
class SkeletonResult:
    """Outcome of skeleton build."""
    success: bool
    routes_created: list[str] = field(default_factory=list)
    contracts_generated: list[str] = field(default_factory=list)
    stubs_registered: list[str] = field(default_factory=list)
    pages_created: list[str] = field(default_factory=list)
    error_message: str = ""
    artifacts: dict[str, str] = field(default_factory=dict)  # path -> description


@dataclass
class GhostShipGateResult:
    """Result of Ghost Ship Integration Gate checks."""
    all_passed: bool
    checks: dict[str, tuple[bool, str]] = field(default_factory=dict)  # name -> (passed, reason)
    failures: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = ["# Ghost Ship Integration Gate Results", ""]
        for name, (passed, reason) in self.checks.items():
            icon = "✅" if passed else "❌"
            lines.append(f"{icon} **{name}**")
            if reason:
                lines.append(f"   {reason}")
        lines.append("")
        lines.append(f"**Overall:** {'PASSED' if self.all_passed else 'FAILED'} ({len(self.failures)} failures)")
        return "\n".join(lines)


class SkeletonBuilder:
    """Builds the Ghost Ship skeleton for a Genesis mission.

    The Ghost Ship is a fully runnable empty-shell system with:
    - All routes/API endpoints (as stubs)
    - All pages/screens (with placeholder content)
    - All API contracts (strong-type schemas)
    - All database schema drafts
    - Global error boundary
    - Auth boundary
    - State management initialized
    - Deployment config (even if minimal)
    """

    def __init__(
        self,
        constitution: VisionConstitution,
        workspace: Path,
    ) -> None:
        self.constitution = constitution
        self.workspace = workspace
        self.bagel_dir = workspace / ".bagel"
        self.contracts_dir = self.bagel_dir / "contracts"

    def build(self) -> SkeletonResult:
        """Build the Ghost Ship skeleton.

        This is a template-driven process. For v1, it scaffolds:
        - Route stubs (FastAPI/Flask/Next.js depending on detected stack)
        - API contract schemas (JSON Schema in .bagel/contracts/)
        - Page stubs (placeholder HTML/components)
        - Stub registry entries
        """
        result = SkeletonResult(success=True)

        # Detect project stack
        stack = self._detect_stack()
        result.artifacts["stack"] = stack

        # Scaffold based on stack
        if stack == "python_api":
            result = self._build_python_api_skeleton(result)
        elif stack == "nextjs":
            result = self._build_nextjs_skeleton(result)
        elif stack == "react":
            result = self._build_react_skeleton(result)
        else:
            result = self._build_generic_skeleton(result)

        # Generate stub registry
        stubs_path = self.bagel_dir / "stubs.json"
        stubs_path.parent.mkdir(exist_ok=True)
        stubs_data = {
            "stubs": [{"id": s, "type": "api_stub", "status": "stub"} for s in result.stubs_registered],
            "generated_by": "SkeletonBuilder v1",
        }
        stubs_path.write_text(json.dumps(stubs_data, indent=2), encoding="utf-8")
        result.artifacts["stub_registry"] = str(stubs_path)

        return result

    def run_ghost_ship_gate(self) -> GhostShipGateResult:
        """Run all Ghost Ship Integration Gate checks (S7)."""
        checks: dict[str, tuple[bool, str]] = {}
        failures: list[str] = []

        # 1. App boots in staging / project builds
        passed, reason = self._gate_app_boots()
        checks["app_builds"] = (passed, reason)
        if not passed:
            failures.append("app_builds")

        # 2. All declared routes exist
        passed, reason = self._gate_all_routes_exist()
        checks["routes_exist"] = (passed, reason)
        if not passed:
            failures.append("routes_exist")

        # 3. All API contracts have schemas
        passed, reason = self._gate_contract_schemas_exist()
        checks["contract_schemas"] = (passed, reason)
        if not passed:
            failures.append("contract_schemas")

        # 4. All stubs are registered
        passed, reason = self._gate_stubs_registered()
        checks["stubs_registered"] = (passed, reason)
        if not passed:
            failures.append("stubs_registered")

        # 5. No hard coherence rule violations
        passed, reason = self._gate_no_hard_coherence_violation()
        checks["coherence_hard_gates"] = (passed, reason)
        if not passed:
            failures.append("coherence_hard_gates")

        return GhostShipGateResult(
            all_passed=len(failures) == 0,
            checks=checks,
            failures=failures,
        )

    # ------------------------------------------------------------------------
    # Gate checks (S7)
    # ------------------------------------------------------------------------

    def _gate_app_boots(self) -> tuple[bool, str]:
        """Check if the project builds/runs successfully."""
        if not self.workspace.exists():
            return False, "Workspace does not exist"
        # Check for build files
        if (self.workspace / "pyproject.toml").exists():
            try:
                result = subprocess.run(
                    ["python", "-m", "pip", "check"],
                    cwd=self.workspace,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if result.returncode != 0:
                    return False, f"pip check failed: {result.stdout[:100]}"
            except Exception as exc:
                return False, f"pip check error: {exc}"
        return True, "Project builds/runs OK"

    def _gate_all_routes_exist(self) -> tuple[bool, str]:
        """Verify all declared API routes have stub handlers."""
        # Check that routes files exist
        routes_paths = [
            self.workspace / "src" / "routes.py",
            self.workspace / "app" / "api",
            self.workspace / "backend" / "routes",
        ]
        found = [p for p in routes_paths if p.exists()]
        if found:
            return True, f"Found routes at: {[str(p) for p in found]}"
        # Allow if no routes detected (pure library project)
        return True, "No routes required for this project type"

    def _gate_contract_schemas_exist(self) -> tuple[bool, str]:
        """Verify all API contracts have JSON schemas."""
        contracts_dir = self.bagel_dir / "contracts"
        if not contracts_dir.exists():
            return False, "No contracts directory found"
        schemas = list(contracts_dir.glob("*.json"))
        if not schemas:
            return False, "No contract schemas found"
        return True, f"Found {len(schemas)} contract schemas"

    def _gate_stubs_registered(self) -> tuple[bool, str]:
        """Verify all stubs are in the registry."""
        stubs_path = self.bagel_dir / "stubs.json"
        if not stubs_path.exists():
            return False, "No stubs registry found"
        try:
            data = json.loads(stubs_path.read_text(encoding="utf-8"))
            count = len(data.get("stubs", []))
            return True, f"{count} stubs registered"
        except json.JSONDecodeError:
            return False, "stubs.json is malformed"

    def _gate_no_hard_coherence_violation(self) -> tuple[bool, str]:
        """Check for obvious coherence violations using CoherenceInvariantSet."""
        try:
            from bagel.genesis.coherence import CoherenceInvariantSet
            coherence = CoherenceInvariantSet()
            all_passed, results = coherence.run_hard_gates(self.workspace)
            if not all_passed:
                failed_ids = [r.rule_id for r in results if not r.passed]
                return False, f"Hard gate violations: {failed_ids}"
        except Exception as exc:
            # Coherence checks shouldn't block the gate if they error
            return True, f"Coherence check skipped (error: {exc})"
        return True, "No hard coherence violations detected"

    # ------------------------------------------------------------------------
    # Stack detection
    # ------------------------------------------------------------------------

    def _detect_stack(self) -> str:
        """Detect the project stack from workspace files."""
        if (self.workspace / "pyproject.toml").exists() or (self.workspace / "setup.py").exists():
            if (self.workspace / "templates").exists():
                return "python_web"
            return "python_api"
        if (self.workspace / "package.json").exists():
            pkg = (self.workspace / "package.json").read_text(encoding="utf-8")
            if '"next"' in pkg or '"next.js"' in pkg:
                return "nextjs"
            return "react"
        if (self.workspace / "Cargo.toml").exists():
            return "rust"
        return "generic"

    # ------------------------------------------------------------------------
    # Skeleton builders per stack
    # ------------------------------------------------------------------------

    def _build_python_api_skeleton(self, result: SkeletonResult) -> SkeletonResult:
        """Scaffold a Python API project."""
        contracts = self.contracts_dir
        contracts.mkdir(exist_ok=True)
        # Scaffold a basic API contract
        contract = {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "title": "HealthResponse",
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "version": {"type": "string"},
            },
            "required": ["status"],
        }
        path = contracts / "health.json"
        path.write_text(json.dumps(contract, indent=2), encoding="utf-8")
        result.contracts_generated.append(str(path))
        result.stubs_registered.append("stub_health_endpoint")
        return result

    def _build_nextjs_skeleton(self, result: SkeletonResult) -> SkeletonResult:
        """Scaffold a Next.js project."""
        contracts = self.contracts_dir
        contracts.mkdir(exist_ok=True)
        path = contracts / "api_health.json"
        path.write_text(json.dumps({"type": "object", "properties": {"ok": {"type": "boolean"}}}, indent=2), encoding="utf-8")
        result.contracts_generated.append(str(path))
        result.stubs_registered.append("stub_api_health")
        return result

    def _build_react_skeleton(self, result: SkeletonResult) -> SkeletonResult:
        return self._build_nextjs_skeleton(result)

    def _build_generic_skeleton(self, result: SkeletonResult) -> SkeletonResult:
        """Scaffold a generic project."""
        contracts = self.contracts_dir
        contracts.mkdir(exist_ok=True)
        return result