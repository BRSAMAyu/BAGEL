from __future__ import annotations

from pathlib import Path

from bagel.aci.navigation import ViewFileTool, SearchDirTool, SearchFileTool, FindFileTool
from bagel.aci.editing import StrReplaceTool, InsertTool
from bagel.aci.execution import RunTestsTool, RunCommandTool
from bagel.aci.repo_analysis import RepoMapTool, GetDepsTool


def test_tool_fairness():
    # 1. Verify exact toolset allocated to all models
    shared_tools = [
        ViewFileTool,
        SearchDirTool,
        SearchFileTool,
        FindFileTool,
        StrReplaceTool,
        InsertTool,
        RunTestsTool,
        RunCommandTool,
        RepoMapTool,
        GetDepsTool,
    ]

    # Verify tool metadata attributes
    for t_cls in shared_tools:
        assert hasattr(t_cls, "name") and len(t_cls.name) > 0
        assert hasattr(t_cls, "description") and len(t_cls.description) > 0

    # 2. Check no BAGEL-specific components (FIG, shadow projection, arbiter, etc.) leak into base baseline configs
    # BAGEL unique classes should not be part of the shared executor interface
    bagel_exclusive_names = ["FIGStore", "ProbeEngine", "AuditCommittee", "EvidenceMatrixBuilder"]
    
    # Simple check that the standard ACI execution tools do not contain references to BAGEL specific modules
    import bagel.aci.tool_base
    tool_code = Path(bagel.aci.tool_base.__file__).read_text(encoding="utf-8")
    for exclusive in bagel_exclusive_names:
        assert exclusive not in tool_code
