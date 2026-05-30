"""Prompt Compiler — unified prompt assembly with cache-aware layering.

Compiles prompts into stable / semi-stable / volatile layers so that:
  - Equivalent calls produce byte-identical stable prefixes (cache hits).
  - Token budgets are enforced by trimming volatile layers first.
  - Up to 4 cache breakpoints are placed at optimal layer boundaries.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from bagel.utils.token_counter import TokenCounter


@dataclass
class CompiledPrompt:
    """Result of compiling a prompt through PromptCompiler."""

    stable_layers: list[str]
    semi_stable_layers: list[str]
    volatile_layers: list[str]
    stable_prefix_hash: str
    full_prompt_hash: str
    total_tokens: int
    budget_remaining: int
    cache_breakpoints: list[int]

    def all_layers(self) -> list[str]:
        """Return all layers concatenated in order."""
        return self.stable_layers + self.semi_stable_layers + self.volatile_layers

    def full_text(self) -> str:
        """Return the complete prompt as a single string."""
        return "\n".join(self.all_layers())


class PromptCompiler:
    """Compiles structured prompt inputs into a budget-aware CompiledPrompt.

    Layer ordering and cache breakpoints:
      Stable 1:   system_prompt + conventions
      Stable 2:   tool_schemas
      Stable 3:   repo_index
      Semi-stable: mpd_summary + constitution + fig_context
      Volatile:   task + feedback + tool_history + error_trace

    Cache breakpoints are placed at the boundaries between these sections
    (up to max_cache_breakpoints, default 4).
    """

    def __init__(
        self,
        token_budget: int = 200_000,
        max_cache_breakpoints: int = 4,
    ) -> None:
        self._token_budget = token_budget
        self._max_cache_breakpoints = max_cache_breakpoints
        self._counter = TokenCounter()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compile(
        self,
        *,
        system_prompt: str,
        tool_schemas: str,
        conventions: str,
        repo_index: str,
        mpd_summary: str = "",
        constitution: str = "",
        fig_context: str = "",
        task: str,
        feedback: str = "",
        tool_history: str = "",
        error_trace: str = "",
        critical_facts: dict[str, str] | None = None,
    ) -> CompiledPrompt:
        """Compile all layers into a CompiledPrompt with budget enforcement."""
        stable_layers = self._build_stable_layers(
            system_prompt, conventions, tool_schemas, repo_index,
        )
        semi_stable_layers = self._build_semi_stable_layers(
            mpd_summary, constitution, fig_context,
        )
        volatile_layers = self._build_volatile_layers(
            task, feedback, tool_history, error_trace,
        )

        # Enforce token budget by trimming volatile layers
        stable_layers, semi_stable_layers, volatile_layers = (
            self._enforce_budget(stable_layers, semi_stable_layers, volatile_layers)
        )

        total_tokens = self._count_all(stable_layers, semi_stable_layers, volatile_layers)
        budget_remaining = max(0, self._token_budget - total_tokens)

        stable_prefix_hash = self._hash_layers(stable_layers)
        full_prompt_hash = self._hash_layers(
            stable_layers + semi_stable_layers + volatile_layers,
        )

        cache_breakpoints = self._compute_cache_breakpoints(
            stable_layers, semi_stable_layers,
        )

        compiled_prompt = CompiledPrompt(
            stable_layers=stable_layers,
            semi_stable_layers=semi_stable_layers,
            volatile_layers=volatile_layers,
            stable_prefix_hash=stable_prefix_hash,
            full_prompt_hash=full_prompt_hash,
            total_tokens=total_tokens,
            budget_remaining=budget_remaining,
            cache_breakpoints=cache_breakpoints,
        )

        if critical_facts:
            from bagel.aci.context_drift_detector import ContextDriftDetector
            detector = ContextDriftDetector()
            detector.check(compiled_prompt, critical_facts, auto_reinject=True)

        return compiled_prompt


    # ------------------------------------------------------------------
    # Layer builders
    # ------------------------------------------------------------------

    @staticmethod
    def _build_stable_layers(
        system_prompt: str,
        conventions: str,
        tool_schemas: str,
        repo_index: str,
    ) -> list[str]:
        layers: list[str] = []
        # Stable 1: system prompt + conventions
        combined_1 = system_prompt
        if conventions:
            combined_1 = combined_1 + "\n" + conventions if combined_1 else conventions
        layers.append(combined_1)
        # Stable 2: tool schemas
        layers.append(PromptCompiler._canonicalize_json_text(tool_schemas))
        # Stable 3: repo index
        layers.append(repo_index)
        return layers

    @staticmethod
    def _canonicalize_json_text(text: str) -> str:
        """Return byte-stable JSON for stable prompt fragments when possible."""
        stripped = text.strip()
        if not stripped:
            return text
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return text
        return json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _build_semi_stable_layers(
        mpd_summary: str,
        constitution: str,
        fig_context: str,
    ) -> list[str]:
        layers: list[str] = []
        if mpd_summary:
            layers.append(mpd_summary)
        if constitution:
            layers.append(constitution)
        if fig_context:
            layers.append(fig_context)
        return layers

    @staticmethod
    def _build_volatile_layers(
        task: str,
        feedback: str,
        tool_history: str,
        error_trace: str,
    ) -> list[str]:
        layers: list[str] = []
        if task:
            layers.append(task)
        if feedback:
            layers.append(feedback)
        if tool_history:
            layers.append(tool_history)
        if error_trace:
            layers.append(error_trace)
        return layers

    # ------------------------------------------------------------------
    # Budget enforcement
    # ------------------------------------------------------------------

    def _enforce_budget(
        self,
        stable: list[str],
        semi_stable: list[str],
        volatile: list[str],
    ) -> tuple[list[str], list[str], list[str]]:
        """Trim volatile layers from the end until within budget.

        If volatile is still over budget after removing all volatile layers,
        trim semi-stable from the end. Stable layers are never trimmed.
        """
        stable_tokens = self._counter.count("\n".join(stable))
        if stable_tokens > self._token_budget:
            # Stable alone exceeds budget — nothing to trim, return as-is
            return stable, semi_stable, volatile

        # Fit semi-stable within remaining budget
        semi_tokens = self._counter.count("\n".join(semi_stable))
        remaining_after_semi = self._token_budget - stable_tokens - semi_tokens

        if remaining_after_semi >= 0:
            # Semi-stable fits; trim volatile to what's left
            trimmed_volatile = self._trim_layers(volatile, remaining_after_semi)
        else:
            # Semi-stable alone exceeds remaining budget; trim it
            semi_budget = self._token_budget - stable_tokens
            semi_stable = self._trim_layers(semi_stable, semi_budget)
            trimmed_volatile = []

        return stable, semi_stable, trimmed_volatile

    def _trim_layers(self, layers: list[str], token_budget: int) -> list[str]:
        """Keep as many layers as fit within token_budget, dropping from the end."""
        result: list[str] = []
        used = 0
        for layer in layers:
            layer_tokens = self._counter.count(layer)
            if used + layer_tokens <= token_budget:
                result.append(layer)
                used += layer_tokens
            else:
                # Try to include a truncated version of this layer
                remaining = token_budget - used
                if remaining > 10:
                    char_budget = self._counter.tokens_to_chars(remaining)
                    truncated = layer[:char_budget] + "\n[...truncated...]"
                    result.append(truncated)
                break
        return result

    # ------------------------------------------------------------------
    # Cache breakpoints
    # ------------------------------------------------------------------

    def _compute_cache_breakpoints(
        self,
        stable: list[str],
        semi_stable: list[str],
    ) -> list[int]:
        """Compute indices in the all_layers() list where cache breakpoints go.

        Strategy (max 4):
          1. After stable[0] (system_prompt + conventions)
          2. After stable[1] (tool_schemas)
          3. After stable[2] (repo_index)
          4. After semi-stable section
        """
        breakpoints: list[int] = []

        # Stable layer boundaries (indices 0, 1, 2 in the full list)
        for i, layer in enumerate(stable):
            if layer.strip():  # only add breakpoint for non-empty layers
                breakpoints.append(i)

        # Semi-stable boundary
        if semi_stable:
            bp = len(stable) + len(semi_stable) - 1
            breakpoints.append(bp)

        # Cap at max_cache_breakpoints
        return breakpoints[: self._max_cache_breakpoints]

    # ------------------------------------------------------------------
    # Hashing
    # ------------------------------------------------------------------

    @staticmethod
    def _hash_layers(layers: list[str]) -> str:
        """Deterministic SHA-256 over concatenated layers."""
        combined = "\n".join(layers)
        return hashlib.sha256(combined.encode("utf-8")).hexdigest()

    # ------------------------------------------------------------------
    # Token counting helpers
    # ------------------------------------------------------------------

    def _count_all(
        self,
        stable: list[str],
        semi_stable: list[str],
        volatile: list[str],
    ) -> int:
        all_text = "\n".join(stable + semi_stable + volatile)
        return self._counter.count(all_text)
