from __future__ import annotations

from enum import StrEnum


class AgentProfile(StrEnum):
    BAGEL_CORE = "bagel_core"
    BAGEL_CODER_INFRA = "bagel_coder_infra"
    BAGEL_BENCHMARK_ADAPTER = "bagel_benchmark_adapter"
    BAGEL_MEMORY_EXT = "bagel_memory_ext"
    BAGEL_GENERAL_AGENT = "bagel_general_agent"


PROFILE_CAPABILITIES: dict[AgentProfile, set[str]] = {
    AgentProfile.BAGEL_CORE: {
        "fig",
        "belief_precommit",
        "shadow_audit",
        "evidence_matrix",
        "probe_attribution",
        "safe_revision",
    },
    AgentProfile.BAGEL_CODER_INFRA: {
        "fig",
        "belief_precommit",
        "shadow_audit",
        "evidence_matrix",
        "probe_attribution",
        "safe_revision",
        "repo_map",
        "search",
        "structured_edit",
        "test_discovery",
        "checkpointing",
    },
    AgentProfile.BAGEL_BENCHMARK_ADAPTER: {
        "fig",
        "belief_precommit",
        "shadow_audit",
        "evidence_matrix",
        "probe_attribution",
        "safe_revision",
        "repo_map",
        "search",
        "structured_edit",
        "test_discovery",
        "checkpointing",
        "benchmark_io_adapter",
    },
    AgentProfile.BAGEL_MEMORY_EXT: {
        "repo_map",
        "search",
        "structured_edit",
        "test_discovery",
        "checkpointing",
        "long_term_memory",
        "skill_library",
    },
    AgentProfile.BAGEL_GENERAL_AGENT: {
        "fig",
        "belief_precommit",
        "terminal_tools",
        "web_tools_optional",
        "gui_tools_optional",
    },
}


def capabilities_for(profile: str | AgentProfile) -> set[str]:
    return set(PROFILE_CAPABILITIES[AgentProfile(profile)])
