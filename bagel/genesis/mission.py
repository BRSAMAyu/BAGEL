"""BAGEL Genesis Mission layer — abstract Mission types and Phase definitions.

This module defines the outer governance loop: Mission → Phase → ValueSlice → CodingTask.
The inner loop (FIG/Evidence/Arbiter) is handled by BagelRuntime.
"""
from __future__ import annotations

import time
import copy

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal


class PhaseStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"


class MissionType(str, Enum):
    GENESIS = "genesis"       # Vision → Product
    SENTINEL = "sentinel"     # Security audit / vulnerability triage


@dataclass
class Phase:
    """A single stage in a Mission's execution pipeline."""
    id: str                          # e.g. "vision_intake", "skeleton", "value_slices"
    name: str                        # Human-readable: "Vision Constitution"
    description: str = ""
    required: bool = True            # Can this phase be skipped?
    skip_for: list[str] = field(default_factory=list)  # Project types that skip this
    steps: list[str] = field(default_factory=list)    # Sub-steps within phase
    status: PhaseStatus = PhaseStatus.PENDING
    started_at: float = 0.0
    completed_at: float = 0.0
    commit_sha: str | None = None
    mpd_entry: str = ""              # Human-readable summary for MPD
    metadata: dict[str, Any] = field(default_factory=dict)

    def duration_seconds(self) -> float:
        if self.started_at and self.completed_at:
            return self.completed_at - self.started_at
        if self.started_at:
            return time.time() - self.started_at
        return 0.0


@dataclass
class PhaseResult:
    """Outcome of executing a single Phase."""
    phase_id: str
    success: bool
    completed_items: list[str] = field(default_factory=list)  # e.g. ["route_auth", "stub_user_api"]
    failed_items: list[str] = field(default_factory=list)
    blocking_issues: list[str] = field(default_factory=list)
    output_artifacts: dict[str, str] = field(default_factory=dict)  # path -> description
    duration_seconds: float = 0.0
    error_message: str = ""


@dataclass
class DeliveryPackage:
    """Final deliverable from a completed Mission."""
    mission_type: MissionType
    workspace_path: str
    product_name: str
    success: bool
    completed_phases: list[str] = field(default_factory=list)
    skipped_phases: list[str] = field(default_factory=list)
    failed_phases: list[str] = field(default_factory=list)
    total_cost_usd: float = 0.0
    total_duration_seconds: float = 0.0
    artifacts: dict[str, str] = field(default_factory=dict)  # artifact type -> path
    test_report: str = ""
    contract_report: str = ""
    redteam_report: str = ""
    decision_ledger_path: str = ""
    stub_closeout_report: str = ""
    coherence_report: str = ""


class Mission(ABC):
    """Abstract base for all mission types.

    GenesisMission = from-vision-to-product
    SentinelMission = full-system security audit
    """

    @abstractmethod
    def get_phases(self) -> list[Phase]:
        """Return ordered list of Phases for this mission."""

    @abstractmethod
    def get_mission_type(self) -> MissionType:
        """Return the mission type identifier."""

    @abstractmethod
    def get_constitution_schema(self) -> dict[str, Any]:
        """Return the JSON schema for this mission's constitution file."""

    def can_skip_phase(self, phase_id: str, project_type: str) -> bool:
        """Check if a phase can be skipped for a given project type."""
        for p in self.get_phases():
            if p.id == phase_id:
                # Required phases can never be skipped
                if p.required:
                    return False
                # Optional phases: skip only if project_type is in skip_for
                return project_type in p.skip_for
        return False

    def get_phase_by_id(self, phase_id: str) -> Phase | None:
        for p in self.get_phases():
            if p.id == phase_id:
                return p
        return None


# ---------------------------------------------------------------------------
# GenesisMission: from vague vision to complete product v1
# ---------------------------------------------------------------------------

GENESIS_PHASES: list[Phase] = [
    Phase(
        "vision_intake",
        "Vision Intake",
        description="Collect and parse the user's product vision. "
                    "Identify the product name, core value proposition, target users, "
                    "and explicit forbidden directions.",
        required=True,
    ),
    Phase(
        "constitution",
        "Vision Constitution",
        description="Write the Vision Constitution file (.bagel/constitution.json). "
                    "Lock product boundaries, define autonomy policy, and establish "
                    "human checkpoint requirements.",
        required=True,
    ),
    Phase(
        "taste_kernel",
        "Taste Kernel + Coherence Invariants",
        description="Define visual direction, forbidden visuals, interaction patterns, "
                    "and coding style. Establish executable coherence rules.",
        required=False,
        skip_for=["cli_tool", "library"],
    ),
    Phase(
        "static_fuzzing",
        "Static Fuzzing",
        description="Generate Missing Belief cards, decision records, and risk map "
                    "by analyzing the known taxonomy (edge states, user journeys, data, "
                    "permissions, AI pipeline, product experience).",
        required=True,
    ),
    Phase(
        "skeleton",
        "Skeleton Era",
        description="Build the Ghost Ship: all routes exist, all API contracts have "
                    "strong-type schemas, all stubs are registered, all core pages exist "
                    "with real navigation flow.",
        required=True,
    ),
    Phase(
        "ghost_ship_gate",
        "Ghost Ship Integration Gate",
        description="Verify S7 exit conditions: app boots, all routes reachable, "
                    "contract tests pass, stubs registered with typed schemas, "
                    "no hard coherence gate violations.",
        required=True,
    ),
    Phase(
        "value_slices",
        "Value Slice Filling",
        description="Implement each user-value-closed slice in order of priority. "
                    "Each slice: UI implemented + state flow + API + AI pipeline (or stub) "
                    "+ empty/loading/error states + contract tests + L1 simulation.",
        required=True,
    ),
    Phase(
        "user_simulation",
        "User Simulation",
        description="Run L2 scenario simulation (generated Playwright scripts per slice). "
                    "Run counterfactual Red-Team oracle. Block release if critical failures.",
        required=False,
        skip_for=["cli_tool"],
    ),
    Phase(
        "release",
        "Release Candidate",
        description="Final coherence checks, stub closeout report, cost report, "
                    "decision ledger export. Package everything into the DeliveryPackage.",
        required=True,
    ),
]


class GenesisMission(Mission):
    """从零开始将模糊愿景转化为完整可运行产品第一版。"""

    def __init__(self, vision_text: str | None = None) -> None:
        self.vision_text = vision_text or ""

    def get_phases(self) -> list[Phase]:
        return [copy.deepcopy(p) for p in GENESIS_PHASES]

    def get_mission_type(self) -> MissionType:
        return MissionType.GENESIS

    def get_constitution_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["product_name", "north_star"],
            "properties": {
                "product_name": {"type": "string"},
                "north_star": {
                    "type": "object",
                    "required": ["one_sentence", "core_value"],
                    "properties": {
                        "one_sentence": {"type": "string"},
                        "core_value": {"type": "string"},
                    },
                },
                "target_users": {
                    "type": "object",
                    "properties": {
                        "primary": {"type": "array", "items": {"type": "string"}},
                        "excluded": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "forbidden_directions": {"type": "array", "items": {"type": "string"}},
                "autonomy_policy": {
                    "type": "object",
                    "properties": {
                        "system_can_decide": {"type": "array", "items": {"type": "string"}},
                        "human_checkpoint_required": {"type": "array", "items": {"type": "string"}},
                    },
                },
            },
        }


# ---------------------------------------------------------------------------
# SentinelMission: full-system security audit and vulnerability fix
# ---------------------------------------------------------------------------

SENTINEL_PHASES: list[Phase] = [
    Phase(
        "scope",
        "Scope Definition",
        description="Define audit scope: target files, languages, severity thresholds, "
                    "and whether auto-fix is enabled.",
        required=True,
    ),
    Phase(
        "explore",
        "Codebase Exploration",
        description="Multi-round parallel exploration of the codebase. "
                    "Build call graphs, dependency maps, and identify attack surfaces.",
        required=True,
    ),
    Phase(
        "triage",
        "Triage + Risk Classification",
        description="Classify findings by severity (CRITICAL/HIGH/MEDIUM/LOW), "
                    "exploitability, and blast radius. Produce a prioritized vulnerability list.",
        required=True,
    ),
    Phase(
        "fix",
        "Fix Generation",
        description="For each vulnerability above the severity threshold, "
                    "generate a fix in isolated shadow workspace. "
                    "Verify fix via test + static analysis.",
        required=True,
    ),
    Phase(
        "verify",
        "Verification",
        description="Run full test suite. Verify no regressions introduced by fixes. "
                    "Validate security controls still function.",
        required=True,
    ),
    Phase(
        "report",
        "Report Generation",
        description="Generate comprehensive audit report: vulnerability list, "
                    "fixes applied, residual risks, and recommendations.",
        required=True,
    ),
]


class SentinelMission(Mission):
    """百万行代码全系统漏洞排查和修复。"""

    def __init__(self, scope_glob: str = "**/*.py") -> None:
        self.scope_glob = scope_glob

    def get_phases(self) -> list[Phase]:
        return [copy.deepcopy(p) for p in SENTINEL_PHASES]

    def get_mission_type(self) -> MissionType:
        return MissionType.SENTINEL

    def get_constitution_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["scope_glob", "severity_threshold"],
            "properties": {
                "scope_glob": {"type": "string"},
                "severity_threshold": {"type": "string", "enum": ["CRITICAL", "HIGH", "MEDIUM"]},
                "auto_fix_enabled": {"type": "boolean"},
                "excluded_paths": {"type": "array", "items": {"type": "string"}},
            },
        }


# ---------------------------------------------------------------------------
# Mission factory
# ---------------------------------------------------------------------------

def create_mission(mission_type: str | MissionType, **kwargs: Any) -> Mission:
    """Factory: create a Mission instance by type name."""
    if mission_type == MissionType.GENESIS or mission_type == "genesis":
        return GenesisMission(**kwargs)
    if mission_type == MissionType.SENTINEL or mission_type == "sentinel":
        return SentinelMission(**kwargs)
    raise ValueError(f"Unknown mission type: {mission_type!r}. Expected: genesis, sentinel")