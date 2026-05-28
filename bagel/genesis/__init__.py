"""BAGEL Genesis — long-running autonomous mission framework.

Outer loop: Mission → Phase → ValueSlice → CodingTask
Inner loop (FIG/Evidence/Arbiter): handled by BagelRuntime
"""
from __future__ import annotations

from bagel.genesis.mission import (
    DeliveryPackage,
    GenesisMission,
    Mission,
    MissionType,
    Phase,
    PhaseResult,
    PhaseStatus,
    SentinelMission,
    create_mission,
)
from bagel.genesis.mpd import MasterProgressDocument, PhaseSnapshot, SliceSnapshot, CostSnapshot
from bagel.genesis.git_discipline import GitDiscipline
from bagel.genesis.runtime import GenesisRuntime, GenesisContext, run_genesis_mission

__all__ = [
    # Mission
    "Mission",
    "GenesisMission",
    "SentinelMission",
    "MissionType",
    "Phase",
    "PhaseStatus",
    "PhaseResult",
    "DeliveryPackage",
    "create_mission",
    # MPD
    "MasterProgressDocument",
    "PhaseSnapshot",
    "SliceSnapshot",
    "CostSnapshot",
    # Git
    "GitDiscipline",
    # Runtime
    "GenesisRuntime",
    "GenesisContext",
    "run_genesis_mission",
]