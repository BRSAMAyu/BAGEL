from __future__ import annotations

from dataclasses import dataclass, field

from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal


NON_DECIDABLE_QUALITIES = {"environment_error", "insufficient_signal", "timeout", "flaky_signal", "noisy_signal"}
NON_DECIDABLE_RESULTS = {"error", "timeout", "skipped"}


@dataclass
class ProbeDegradationTracker:
    max_repeated_non_decidable: int = 2
    counts: dict[str, int] = field(default_factory=dict)
    undecidable_families: set[str] = field(default_factory=set)

    def observe(self, probe: ProbeProposal, feedback: FeedbackNode) -> str:
        family = self.family_key(probe)
        if self.is_non_decidable(feedback):
            self.counts[family] = self.counts.get(family, 0) + 1
            if self.counts[family] >= self.max_repeated_non_decidable:
                self.undecidable_families.add(family)
                return "undecidable_cluster"
            return "non_decidable_once"
        self.counts[family] = 0
        return "decidable"

    def should_skip(self, probe: ProbeProposal) -> bool:
        return self.family_key(probe) in self.undecidable_families

    @staticmethod
    def is_non_decidable(feedback: FeedbackNode) -> bool:
        return feedback.signal_quality in NON_DECIDABLE_QUALITIES or feedback.result in NON_DECIDABLE_RESULTS

    @staticmethod
    def family_key(probe: ProbeProposal) -> str:
        targets = ",".join(sorted(probe.target_beliefs))
        return f"{probe.mutation_operator}:{probe.target_invariant}:{targets}"
