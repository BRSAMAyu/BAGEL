"""Context Drift Detector — ensures critical facts survive prompt compilation.

After a prompt is compiled, this module verifies that essential facts
(e.g. blocking issues, current phase, target files, human checkpoints)
are still present in the final output. If not, it reports which facts
are missing so the caller can re-inject them.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DriftResult:
    """Outcome of a drift check."""

    drifted: bool
    missing_facts: list[str] = field(default_factory=list)
    reinjected: bool = False

    @property
    def ok(self) -> bool:
        return not self.drifted


# Canonical fact keys that should always be present in a compiled prompt.
CRITICAL_FACT_KEYS = (
    "mpd_blocking_issues",
    "current_phase",
    "target_files",
    "human_checkpoint_requirements",
)


class ContextDriftDetector:
    """Checks compiled prompts for missing critical facts.

    Usage::

        detector = ContextDriftDetector()
        result = detector.check(compiled_prompt, critical_facts={
            "mpd_blocking_issues": "must fix auth bug",
            "current_phase": "implementation",
            "target_files": "src/auth.py, tests/test_auth.py",
            "human_checkpoint_requirements": "get approval before deploy",
        })
        if result.drifted:
            # Re-inject missing facts...
    """

    def __init__(self, critical_keys: tuple[str, ...] | None = None) -> None:
        self._critical_keys = critical_keys or CRITICAL_FACT_KEYS

    def check(
        self,
        compiled,  # CompiledPrompt — duck-typed to avoid circular import
        critical_facts: dict[str, str],
        *,
        auto_reinject: bool = False,
    ) -> DriftResult:
        """Check whether *compiled* contains all critical facts.

        Parameters
        ----------
        compiled : CompiledPrompt
            The compiled prompt to verify.
        critical_facts : dict[str, str]
            Map of fact key -> fact value text that must appear in the prompt.
        auto_reinject : bool
            If True, missing facts are appended as a new volatile layer.

        Returns
        -------
        DriftResult
        """
        prompt_text = compiled.full_text()

        missing: list[str] = []
        for key in self._critical_keys:
            value = critical_facts.get(key, "")
            if not value:
                # Fact not provided by caller — skip
                continue
            # Check if the fact value text appears anywhere in the prompt
            if value not in prompt_text:
                missing.append(key)

        drifted = len(missing) > 0
        reinjected = False

        if drifted and auto_reinject:
            self._reinject(compiled, critical_facts, missing)
            reinjected = True
            # After re-injection, missing is resolved
            drifted = False
            missing = []

        return DriftResult(
            drifted=drifted,
            missing_facts=missing,
            reinjected=reinjected,
        )

    @staticmethod
    def _reinject(
        compiled,
        critical_facts: dict[str, str],
        missing_keys: list[str],
    ) -> None:
        """Append missing facts as a new volatile layer on the compiled prompt.

        Deduplicates against any previous reinjection layers to prevent
        unbounded growth when check() is called multiple times.
        """
        # Build set of already-reinjected keys from previous drift layers
        existing_reinjected: set[str] = set()
        for layer in compiled.volatile_layers:
            if "[DRIFT REINJECTION" in layer:
                for line in layer.splitlines():
                    if line.startswith("- "):
                        key = line[2:].split(":")[0].strip()
                        existing_reinjected.add(key)

        lines: list[str] = ["[DRIFT REINJECTION - Critical Facts]"]
        for key in missing_keys:
            if key in existing_reinjected:
                continue
            value = critical_facts.get(key, "")
            if value:
                lines.append(f"- {key}: {value}")

        if len(lines) <= 1:
            # All keys already reinjected — nothing to add
            return

        injection_text = "\n".join(lines)
        compiled.volatile_layers.append(injection_text)

        # Update total tokens (approximate — no re-count needed for correctness
        # of the check itself, but keep the attribute consistent)
        from bagel.utils.token_counter import TokenCounter
        counter = TokenCounter()
        compiled.total_tokens += counter.count(injection_text)
        compiled.budget_remaining = max(0, compiled.budget_remaining - counter.count(injection_text))

        # Recompute full prompt hash
        import hashlib
        combined = "\n".join(compiled.all_layers())
        compiled.full_prompt_hash = hashlib.sha256(combined.encode("utf-8")).hexdigest()
