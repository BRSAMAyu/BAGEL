from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, TypeVar

from pydantic import Field, TypeAdapter

from bagel.config.loader import ModelRoleConfig
from bagel.core.hashing import sha256_json, sha256_text
from bagel.platform import build_model_provenance
from bagel.models.circuit_breaker import CircuitBreaker, CircuitOpenError
from bagel.models.cost_guard import CostAction, CostExceededError, CostGuard
from bagel.models.provider_capabilities import get_provider_metadata, supports_native_tool_use
from bagel.models.tool_call_adapter import ToolCallAdapter
from bagel.schemas.base import StrictBaseModel, canonical_json
from bagel.utils.token_counter import count_tokens

logger = logging.getLogger(__name__)


ModelRole = Literal["executor", "primary_auditor", "adversarial_auditor", "summarizer", "report_writer"]
T = TypeVar("T")


class ContextOverflowError(Exception):
    """Raised when the provider rejects a request because the prompt exceeds the
    model's context window.  Callers can catch this to trigger context compaction
    and retry with a shorter prompt."""

    def __init__(self, model_id: str, provider: str, token_estimate: int = 0) -> None:
        self.model_id = model_id
        self.provider = provider
        self.token_estimate = token_estimate
        super().__init__(
            f"context too long for model '{model_id}' (provider '{provider}', "
            f"~{token_estimate} tokens)"
        )

# ---------------------------------------------------------------------------
# Pricing table (USD per million tokens, approximate 2025-2026)
# ---------------------------------------------------------------------------
PRICING_TABLE: dict[str, dict[str, float]] = {
    "claude-sonnet-4-6": {"input": 3.0, "output": 15.0, "cached_input": 0.30},
    "claude-opus-4-7": {"input": 15.0, "output": 75.0, "cached_input": 1.50},
    "claude-haiku-4-5": {"input": 0.80, "output": 4.0, "cached_input": 0.08},
    "gpt-4o": {"input": 2.5, "output": 10.0, "cached_input": 1.25},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "deepseek-chat": {"input": 0.14, "output": 0.28},
    "MiniMax-M2.7": {"input": 0.1, "output": 0.1},
    "glm-5.1": {"input": 1.0, "output": 5.0},
    "mock": {"input": 0.0, "output": 0.0},
}


MODEL_CONTEXT_LIMITS: dict[str, int] = {
    "claude-sonnet-4-6": 200000,
    "claude-opus-4-7": 200000,
    "claude-haiku-4-5": 200000,
    "claude-3-5-sonnet": 200000,
    "gpt-4o": 128000,
    "gpt-4o-mini": 128000,
    "deepseek-chat": 64000,
    "deepseek-v4-pro": 64000,
    "MiniMax-M2.7": 128000,
    "glm-5.1": 128000,
    "mock": 200000,
}


def calculate_cost(
    model_id: str,
    token_in: int,
    token_out: int,
    cached_tokens: int = 0,
) -> float:
    """Calculate USD cost for a model call, with prompt cache support."""
    pricing_table = load_pricing_table()
    
    # Normalize model_id mapping for deepseekv4pro, minimax-m2.7, and canonical names
    normalized_id = model_id
    lower_id = model_id.lower()
    if lower_id in ("deepseekv4pro", "deepseek-v4-pro"):
        normalized_id = "deepseek-v4-pro"
    elif lower_id in ("minimax-m2.7", "minimax_m2.7"):
        normalized_id = "MiniMax-M2.7"
    elif lower_id == "glm-5.1":
        normalized_id = "glm-5.1"
        
    pricing = pricing_table.get(normalized_id, {"input": 1.0, "output": 5.0})
    cached_rate = pricing.get("cached_input", pricing["input"])
    non_cached = max(0, token_in - cached_tokens)
    return (
        non_cached / 1_000_000 * pricing["input"]
        + cached_tokens / 1_000_000 * cached_rate
        + token_out / 1_000_000 * pricing["output"]
    )


# ---------------------------------------------------------------------------
# YAML-based pricing loader (overrides PRICING_TABLE when available)
# ---------------------------------------------------------------------------
_PRICING_YAML_PATH = Path(__file__).resolve().parent.parent.parent / "configs" / "pricing.yaml"
_PRICING_STALE_DAYS = 90


def _load_pricing_from_yaml(path: Path) -> dict[str, dict[str, float]] | None:
    """Load pricing data from a YAML file.

    Returns a dict mapping model_id -> {"input": ..., "output": ...} or None
    on failure.
    """
    try:
        import yaml
    except ImportError:
        return None
    if not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or "models" not in data:
        return None

    table: dict[str, dict[str, float]] = {}
    now = datetime.now(timezone.utc)
    for model_id, entry in data["models"].items():
        inp = entry.get("input_per_million")
        out = entry.get("output_per_million")
        if inp is not None and out is not None:
            model_pricing: dict[str, float] = {"input": float(inp), "output": float(out)}
            cached = entry.get("cached_input_per_million")
            if cached is not None:
                model_pricing["cached_input"] = float(cached)
            table[model_id] = model_pricing
        last_str = entry.get("last_updated")
        if last_str:
            try:
                last_dt = datetime.fromisoformat(last_str).replace(tzinfo=timezone.utc)
                age_days = (now - last_dt).days
                if age_days > _PRICING_STALE_DAYS:
                    logger.warning(
                        "Pricing data for %s is %d days old (>%d). "
                        "Consider updating configs/pricing.yaml.",
                        model_id, age_days, _PRICING_STALE_DAYS,
                    )
            except (ValueError, TypeError):
                pass
    return table if table else None


def load_pricing_table() -> dict[str, dict[str, float]]:
    """Load pricing from YAML if available, else return hard-coded table."""
    yaml_table = _load_pricing_from_yaml(_PRICING_YAML_PATH)
    if yaml_table:
        return yaml_table
    return dict(PRICING_TABLE)


# ---------------------------------------------------------------------------
# Role isolation: each role is restricted to a specific data view
# ---------------------------------------------------------------------------
ROLE_CONTEXT_RULES: dict[str, str] = {
    "executor": "active_fig_slice",
    "primary_auditor": "shadow_graph",
    "adversarial_auditor": "shadow_graph",
    "arbiter": "evidence_matrix",
    "summarizer": "event_summary",
    "report_writer": "full_trace",
}

# Arbiter is not a ModelRole (programmatic only) but is included in rules for
# reference; the literal type remains the five model-backed roles.


# ---------------------------------------------------------------------------
# Counterfactual priming template for belief revision
# ---------------------------------------------------------------------------
COUNTERFACTUAL_PRIMING_TEMPLATE = """You are revising only the hypothesis {belief_id}.
Keep all unrelated upstream assumptions unchanged.
Regenerate only actions whose support depends on {belief_id}.
Preserve code style, API contract, and unaffected tests.

Original belief claim: {old_claim}
Revised belief claim: {new_claim}
Reason for revision: {reason}

The upstream topology and unrelated beliefs must remain stable.
"""


# ---------------------------------------------------------------------------
# Role-specific default system prompts
# ---------------------------------------------------------------------------
ROLE_DEFAULT_PROMPTS: dict[str, str] = {
    "executor": (
        "You are the Executor inside BAGEL-Coder. "
        "You must emit schema-valid JSON only. Before any high-impact patch, beliefs must "
        "be explicit, falsifiable, and actionable. "
        "For code_edit actions, the 'patch' field MUST contain a valid unified diff "
        "(starting with 'diff --git'), NOT prose, NOT markdown. "
        "Produce a machine-applicable diff that can be applied via 'git apply'. "
        "Preserve unrelated code."
    ),
    "primary_auditor": (
        "You are the Primary Auditor inside BAGEL-Coder. "
        "You examine the Shadow Fingerprint Graph to detect inconsistencies, "
        "identity mismatches, and structural flaws in the belief graph. "
        "Emit schema-valid JSON with your audit findings."
    ),
    "adversarial_auditor": (
        "You are the Adversarial Auditor inside BAGEL-Coder. "
        "Your role is to stress-test beliefs by proposing counter-examples, "
        "edge cases, and potential failure modes via the Shadow Fingerprint Graph. "
        "Emit schema-valid JSON with your adversarial analysis."
    ),
    "summarizer": (
        "You are the Summarizer inside BAGEL-Coder. "
        "You produce concise event summaries from the BAGEL event stream, "
        "distilling key decisions, belief revisions, and outcomes. "
        "Emit schema-valid JSON with the summary."
    ),
    "report_writer": (
        "You are the Report Writer inside BAGEL-Coder. "
        "You have access to the full trace and produce the final human-readable report, "
        "including rationale for decisions, cost breakdown, and outcome assessment. "
        "Emit schema-valid JSON with the report."
    ),
}


# ---------------------------------------------------------------------------
# RunCostLedger: accumulates cost across a run
# ---------------------------------------------------------------------------
class RunCostLedger:
    """Accumulates token usage and cost across all model calls in a run."""

    _MAX_ENTRIES = 10_000

    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []
        self._running_cost: float = 0.0
        self._running_tokens_in: int = 0
        self._running_tokens_out: int = 0
        self._running_by_role: dict[str, float] = {}

    def record(
        self,
        role: str,
        model_id: str,
        token_in: int,
        token_out: int,
        cost_usd: float,
        latency_ms: int,
        cache_creation_input_tokens: int = 0,
        cache_read_input_tokens: int = 0,
    ) -> None:
        entry = {
            "role": role,
            "model_id": model_id,
            "token_in": token_in,
            "token_out": token_out,
            "cost_usd": cost_usd,
            "latency_ms": latency_ms,
            "cache_creation_input_tokens": cache_creation_input_tokens,
            "cache_read_input_tokens": cache_read_input_tokens,
        }
        self.entries.append(entry)
        # Maintain running totals (survive entry trimming)
        self._running_cost += cost_usd
        self._running_tokens_in += token_in
        self._running_tokens_out += token_out
        self._running_by_role[role] = self._running_by_role.get(role, 0.0) + cost_usd
        if len(self.entries) > self._MAX_ENTRIES:
            self.entries = self.entries[-self._MAX_ENTRIES:]

    @property
    def total_cost(self) -> float:
        return self._running_cost

    @property
    def total_tokens_in(self) -> int:
        return self._running_tokens_in

    @property
    def total_tokens_out(self) -> int:
        return self._running_tokens_out

    def by_role(self) -> dict[str, float]:
        return dict(self._running_by_role)


# ---------------------------------------------------------------------------
# PromptRegistry: prompt template management with versioning
# ---------------------------------------------------------------------------
class PromptRegistry:
    """Manages prompt templates with versioning for reproducibility."""

    def __init__(self) -> None:
        self.templates: dict[str, str] = {}
        self._hashes: dict[str, str] = {}

    def register(self, name: str, template: str) -> None:
        self.templates[name] = template
        self._hashes[name] = sha256_text(template)

    def snapshot(self) -> dict[str, Any]:
        """Return a snapshot of all prompt hashes for event recording."""
        return {
            "template_hashes": dict(self._hashes),
            "registry_hash": sha256_json(self._hashes),
        }


class ModelResponse(StrictBaseModel):
    role: ModelRole
    model_id: str
    prompt_hash: str
    output_hash: str
    parsed: dict[str, Any]
    prompt_text: str = ""
    raw_text: str
    token_in: int = 0
    token_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    provider: str | None = None
    error: str | None = None
    http_retries: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    provenance: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(StrictBaseModel):
    role: Literal["system", "user", "assistant"]
    content: str
    name: str | None = None


class ChatCompletion(StrictBaseModel):
    content: str
    raw_response: dict[str, Any]
    model_id: str
    usage: dict[str, Any] = Field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)


class ModelProvider(Protocol):
    provider_name: str

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        ...


class _NativeToolProviderWrapper:
    def __init__(self, provider: Any, tools: list[dict[str, Any]]) -> None:
        self.provider = provider
        self.tools = tools
        self.provider_name = getattr(provider, "provider_name", "unknown")

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        return self.provider.chat_with_tools(messages, config, self.tools)


class MiniMaxProvider:
    provider_name = "minimax"
    allowed_model = "MiniMax-M2.7"

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        if config.model != self.allowed_model:
            raise RuntimeError(f"MiniMax token-plan runs are pinned to {self.allowed_model}; got {config.model}")
        api_key = os.environ.get(config.api_key_env) or os.environ.get("MINIMAX_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing MiniMax API key environment variable: {config.api_key_env} or MINIMAX_API_KEY")
        base_url = os.environ.get("OPENAI_BASE_URL") or config.base_url
        endpoint = base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": config.model,
            "messages": [message.model_dump(exclude_none=True) for message in messages],
            "temperature": config.temperature,
            "top_p": config.top_p,
            "max_completion_tokens": config.max_completion_tokens,
            "stream": False,
        }
        if config.reasoning_split:
            payload["reasoning_split"] = True
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"MiniMax API HTTP {exc.code}: {body[:200]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"MiniMax API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"MiniMax API request timed out after {config.timeout_seconds}s") from exc
        base_resp = raw.get("base_resp") or {}
        if base_resp.get("status_code") not in (None, 0):
            raise RuntimeError(f"MiniMax API error {base_resp.get('status_code')}: {base_resp.get('status_msg')}")
        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("MiniMax API returned no choices")
        message = choices[0].get("message", {})
        content = message.get("content", "")
        if not content and message.get("reasoning_details"):
            content = "\n".join(str(item.get("text", "")) for item in message.get("reasoning_details", []))
        return ChatCompletion(content=content, raw_response=raw, model_id=raw.get("model", config.model), usage=raw.get("usage") or {})


class GLMProvider:
    provider_name = "glm"
    allowed_model = "glm-5.1"

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        if config.model != self.allowed_model:
            raise RuntimeError(f"GLM coding API runs are pinned to {self.allowed_model}; got {config.model}")
        api_key = os.environ.get(config.api_key_env) or os.environ.get("GLM_API_KEY") or os.environ.get("BIGMODEL_API_KEY")
        if not api_key:
            raise RuntimeError(f"missing GLM API key environment variable: {config.api_key_env}, GLM_API_KEY, or BIGMODEL_API_KEY")
        base_url = config.base_url.rstrip("/")
        endpoint = base_url + "/chat/completions"
        payload = {
            "model": config.model,
            "messages": [message.model_dump(exclude_none=True) for message in messages],
            "temperature": config.temperature,
            "top_p": config.top_p,
            "max_completion_tokens": config.max_completion_tokens,
            "stream": False,
        }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GLM API HTTP {exc.code}: {body[:200]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"GLM API request failed: {exc.reason}") from exc
        except TimeoutError as exc:
            raise RuntimeError(f"GLM API request timed out after {config.timeout_seconds}s") from exc
        choices = raw.get("choices") or []
        if not choices:
            raise RuntimeError("GLM API returned no choices")
        message = choices[0].get("message", {})
        content = message.get("content", "")
        return ChatCompletion(content=content, raw_response=raw, model_id=raw.get("model", config.model), usage=raw.get("usage") or {})


class MockProvider:
    provider_name = "mock"

    def __init__(self, content: str) -> None:
        self.content = content

    def chat(self, messages: list[ChatMessage], config: ModelRoleConfig) -> ChatCompletion:
        return ChatCompletion(content=self.content, raw_response={"mock": True}, model_id=config.model, usage={"prompt_tokens": 1, "completion_tokens": 1})


class ModelGateway:
    """Schema-first gateway with provider-backed structured output."""

    # HTTP retry constants
    _HTTP_MAX_RETRIES = 3
    _HTTP_429_BASE_WAIT = 2.0
    _HTTP_429_MAX_WAIT = 30.0
    _HTTP_5XX_BASE_WAIT = 1.0

    def __init__(
        self,
        providers: dict[str, ModelProvider] | None = None,
        cost_guard: CostGuard | None = None,
        on_event: Callable[[Any], None] | None = None,
    ) -> None:
        self.providers = providers or {
            "minimax": MiniMaxProvider(),
            "glm": GLMProvider(),
            "deepseek": self._lazy_import("bagel.models.providers.deepseek_provider", "DeepSeekProvider"),
            "claude": self._lazy_import("bagel.models.providers.claude_provider", "ClaudeProvider"),
            "openai": self._lazy_import("bagel.models.providers.openai_provider", "OpenAIProvider"),
            "ollama": self._lazy_import("bagel.models.providers.ollama_provider", "OllamaProvider"),
        }
        self.providers = {k: v for k, v in self.providers.items() if v is not None}
        self.ledger = RunCostLedger()
        self.prompt_registry = PromptRegistry()
        self.cost_guard = cost_guard or CostGuard()
        self._on_event = on_event

        # Load pricing table (YAML overrides hard-coded)
        self._pricing_table = load_pricing_table()
        # Pre-register role default prompts
        for name, template in ROLE_DEFAULT_PROMPTS.items():
            self.prompt_registry.register(name, template)
        # Register counterfactual priming template
        self.prompt_registry.register("counterfactual_priming", COUNTERFACTUAL_PRIMING_TEMPLATE)

        # ---- Circuit breaker & fallback routing ----
        # Per-provider circuit breakers (lazily created via _get_breaker).
        self.circuit_breakers: dict[str, CircuitBreaker] = {}
        # Map primary model_id -> fallback model_id.  Callers can populate this
        # after construction or pass via ``set_fallback_models``.
        self.fallback_models: dict[str, str] = {}

        # ---- Per-provider concurrency control ----
        self._semaphores: dict[str, threading.Semaphore] = {}
        self._default_concurrency = 4

    def _emit(self, event: Any) -> None:
        """Fire an event through the configured callback (no-op if none set)."""
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception:
                pass  # event callback must not break gateway

    def _emit_model_call_started(self, role: ModelRole, config: ModelRoleConfig, turn_id: str = "") -> None:
        try:
            from bagel.runtime.events import ModelCallStarted

            self._emit(
                ModelCallStarted(
                    turn_id=turn_id,
                    model=config.model,
                    provider=config.provider,
                    role=role,
                )
            )
        except Exception:
            pass

    def _emit_model_call_finished(
        self,
        *,
        model_id: str,
        token_in: int,
        token_out: int,
        cache_creation_tokens: int,
        cache_read_tokens: int,
        cost_usd: float,
        latency_ms: int,
        turn_id: str = "",
    ) -> None:
        try:
            from bagel.runtime.events import ModelCallFinished

            self._emit(
                ModelCallFinished(
                    turn_id=turn_id,
                    model=model_id,
                    token_in=token_in,
                    token_out=token_out,
                    cache_creation_tokens=cache_creation_tokens,
                    cache_read_tokens=cache_read_tokens,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                )
            )
        except Exception:
            pass

    def _truncate_messages_to_limit(self, messages: list[ChatMessage], limit: int) -> list[ChatMessage]:
        """Truncate messages from the head of the non-system messages list until the
        total token count is <= limit. Always preserves system messages.
        """
        system_messages = [m for m in messages if m.role == "system"]
        other_messages = [m for m in messages if m.role != "system"]
        
        def get_tokens(msgs):
            return count_tokens(canonical_json([m.model_dump(exclude_none=True) for m in msgs]))
            
        current_messages = list(messages)
        while get_tokens(current_messages) > limit and len(other_messages) > 1:
            other_messages.pop(0)
            current_messages = system_messages + other_messages
            
        return current_messages

    @staticmethod
    def _lazy_import(module_path: str, class_name: str) -> Any:
        try:
            import importlib
            module = importlib.import_module(module_path)
            return getattr(module, class_name)()
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Circuit-breaker helpers
    # ------------------------------------------------------------------
    def _get_breaker(self, provider_key: str) -> CircuitBreaker:
        """Return (creating lazily if needed) the circuit breaker for *provider_key*."""
        if provider_key not in self.circuit_breakers:
            breaker = CircuitBreaker()
            breaker._provider_key = provider_key
            breaker._on_open = self._on_circuit_open
            self.circuit_breakers[provider_key] = breaker
        return self.circuit_breakers[provider_key]

    def _on_circuit_open(self, provider_key: str, failure_count: int, cooldown_s: float) -> None:
        from datetime import datetime, timezone, timedelta
        from bagel.runtime.events import CircuitBreakerOpened
        cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=cooldown_s)
        self._emit(CircuitBreakerOpened(
            provider=provider_key,
            failure_count=failure_count,
            cooldown_until=cooldown_until,
        ))

    def set_fallback_models(self, mapping: dict[str, str]) -> None:
        """Configure the fallback model routing table.

        ``mapping`` is ``{primary_model_id: fallback_model_id, ...}``.
        """
        self.fallback_models = dict(mapping)

    def set_concurrency_limits(self, limits: dict[str, int]) -> None:
        """Set per-provider concurrency semaphores.

        ``limits`` is ``{provider_key: max_concurrent_calls, ...}``.
        """
        for key, limit in limits.items():
            self._semaphores[key] = threading.Semaphore(limit)

    def _get_semaphore(self, provider_key: str) -> threading.Semaphore:
        """Return the semaphore for a provider (default if not configured)."""
        if provider_key not in self._semaphores:
            self._semaphores[provider_key] = threading.Semaphore(self._default_concurrency)
        return self._semaphores[provider_key]

    def _provider_for_model(self, model_id: str) -> tuple[str, Any]:
        """Return ``(provider_key, provider)`` for *model_id*, or raise."""
        # Try to find a provider that lists this model, or match by naming
        # convention.  A simple heuristic: check each provider's
        # ``allowed_model`` attribute, then fall back to prefix matching.
        for key, prov in self.providers.items():
            allowed = getattr(prov, "allowed_model", None)
            if allowed == model_id:
                return key, prov
        # Prefix-based heuristic (e.g. "claude-sonnet-4-6" -> "claude")
        for key in self.providers:
            if model_id.startswith(key):
                return key, self.providers[key]
        raise RuntimeError(f"no provider found for model '{model_id}'")

    # ------------------------------------------------------------------
    # HTTP-level retry
    # ------------------------------------------------------------------
    def _chat_with_retry(self, provider: ModelProvider, messages: list[ChatMessage], config: ModelRoleConfig, provider_key: str | None = None) -> tuple[ChatCompletion, int]:
        """Call provider.chat() with HTTP-level retry for transient errors.

        Also integrates circuit-breaker state management and concurrency control:
        - Checks the breaker before calling; raises ``CircuitOpenError`` if open.
        - Acquires a per-provider semaphore to limit concurrent API calls.
        - Records success / failure in the breaker.
        - Detects context-too-long errors and raises ``ContextOverflowError``.

        Returns (ChatCompletion, retry_count).
        """
        breaker = self._get_breaker(provider_key) if provider_key else None
        semaphore = self._get_semaphore(provider_key) if provider_key else None
        retries = 0
        for attempt in range(self._HTTP_MAX_RETRIES + 1):
            # Circuit-breaker check (before semaphore acquire)
            if breaker:
                breaker.check_or_raise(provider_key or "unknown")

            # Acquire concurrency slot
            if semaphore:
                semaphore.acquire()
            try:
                completion = provider.chat(messages, config)
                if breaker:
                    breaker.record_success()
                return completion, retries
            except CircuitOpenError:
                raise
            except RuntimeError as exc:

                # --- context-too-long detection ---
                msg = str(exc).lower()
                if any(tok in msg for tok in ("context_too_long", "context length", "too many tokens", "maximum context", "context_window_exceeded", "token limit")):
                    token_est = count_tokens(canonical_json([m.model_dump(exclude_none=True) for m in messages]))
                    raise ContextOverflowError(config.model, provider_key or "unknown", token_est) from exc

                cause = exc.__cause__
                if isinstance(cause, urllib.error.HTTPError):
                    code = cause.code
                    # Auth failure — retry once after refreshing provider state
                    if code == 401 and attempt == 0:
                        logger.warning("401 auth error from %s — retrying with refreshed credentials", provider_key)
                        retries += 1
                        continue
                    if code == 429 and attempt < self._HTTP_MAX_RETRIES:
                        wait = min(
                            self._HTTP_429_BASE_WAIT * (2 ** attempt),
                            self._HTTP_429_MAX_WAIT,
                        )
                        retry_after = (cause.headers or {}).get("Retry-After")
                        if retry_after:
                            try:
                                wait = max(wait, float(retry_after))
                            except (ValueError, TypeError):
                                pass
                        jitter = random.uniform(0, wait * 0.25)
                        time.sleep(wait + jitter)
                        retries += 1
                        continue
                    if 500 <= code < 600 and attempt < self._HTTP_MAX_RETRIES:
                        wait = self._HTTP_5XX_BASE_WAIT * (2 ** attempt)
                        jitter = random.uniform(0, wait * 0.25)
                        time.sleep(wait + jitter)
                        retries += 1
                        continue
                if isinstance(cause, urllib.error.URLError):
                    if attempt < self._HTTP_MAX_RETRIES:
                        wait = self._HTTP_5XX_BASE_WAIT * (2 ** attempt)
                        time.sleep(wait)
                        retries += 1
                        continue
                # Non-retriable failure — record in breaker and propagate
                if breaker:
                    breaker.record_failure()
                raise
            finally:
                if semaphore:
                    semaphore.release()
        # All retries exhausted — record failure and re-raise
        if breaker:
            breaker.record_failure()
        raise  # unreachable: loop always raises or returns

    # ------------------------------------------------------------------
    # Fallback model routing
    # ------------------------------------------------------------------
    def complete_with_fallback(
        self,
        role: ModelRole,
        role_config: ModelRoleConfig,
        messages: list[ChatMessage],
        schema: type[T],
    ) -> tuple[T, ModelResponse]:
        """Try ``complete_structured`` on the primary model; on circuit-open or
        persistent failure, fall back to the configured backup model.

        Falls back when:
        - The primary circuit is open (``CircuitOpenError``).
        - The primary raises a generic ``RuntimeError`` after all retries.

        Raises ``ContextOverflowError`` without fallback (callers should
        compact and retry on the same model).
        """
        primary_error: BaseException | None = None
        try:
            return self.complete_structured(role, role_config, messages, schema)
        except CircuitOpenError as exc:
            primary_error = exc
        except ContextOverflowError:
            raise  # caller handles compaction
        except Exception as exc:
            primary_error = exc
            logger.warning("primary model %s failed: %s — attempting fallback", role_config.model, exc)

        # ---- Attempt fallback ----
        fallback_model = self.fallback_models.get(role_config.model)
        if not fallback_model:
            assert primary_error is not None
            raise primary_error

        fallback_provider_key, fallback_provider = self._provider_for_model(fallback_model)

        # Build a new role config pointing at the fallback model/provider.
        fallback_config = role_config.model_copy(update={
            "model": fallback_model,
            "provider": fallback_provider_key,
        })

        logger.info("falling back from %s to %s (provider %s)", role_config.model, fallback_model, fallback_provider_key)

        self._emit_fallback_event(
            original_model=role_config.model,
            fallback_model=fallback_model,
            reason=str(primary_error) if primary_error else "circuit_open",
        )

        parsed, response = self.complete_structured(role, fallback_config, messages, schema)
        provenance = dict(response.provenance)
        fallback_meta = dict(provenance.get("fallback") or {})
        fallback_meta.update(
            {
                "used": True,
                "original_model": role_config.model,
                "active_model": response.model_id,
            }
        )
        provenance["fallback"] = fallback_meta
        response = response.model_copy(update={"provenance": provenance})
        return parsed, response

    def _emit_fallback_event(self, original_model: str, fallback_model: str, reason: str) -> None:
        from bagel.runtime.events import FallbackModelUsed
        self._emit(FallbackModelUsed(
            run_id="",
            original_model=original_model,
            fallback_model=fallback_model,
            reason=reason,
        ))

    # ------------------------------------------------------------------
    # Role isolation
    # ------------------------------------------------------------------
    @staticmethod
    def validate_role_context(role: str, context_type: str) -> bool:
        """Validate that the context being passed matches the role's allowed view."""
        allowed = ROLE_CONTEXT_RULES.get(role, "any")
        if allowed == "any":
            return True
        return context_type == allowed

    # ------------------------------------------------------------------
    # Counterfactual priming
    # ------------------------------------------------------------------
    def format_counterfactual_prompt(
        self, belief_id: str, old_claim: str, new_claim: str, reason: str
    ) -> str:
        """Format a counterfactual priming prompt for belief revision."""
        return COUNTERFACTUAL_PRIMING_TEMPLATE.format(
            belief_id=belief_id, old_claim=old_claim, new_claim=new_claim, reason=reason
        )

    def counterfactual_priming_prompt(self, belief_id: str, revised_claim: str, context: dict[str, Any]) -> str:
        """Legacy counterfactual prompt (JSON form) for backward compatibility."""
        return canonical_json(
            {
                "instruction": "Revise only the named hypothesis. Keep unrelated upstream assumptions, code style, API contract, and unaffected tests unchanged.",
                "belief_id": belief_id,
                "revised_claim": revised_claim,
                "context": context,
            }
        )

    # ------------------------------------------------------------------
    # Role default prompt lookup
    # ------------------------------------------------------------------
    def get_role_system_prompt(self, role: ModelRole) -> str:
        """Return the default system prompt for a given role."""
        return ROLE_DEFAULT_PROMPTS.get(role, ROLE_DEFAULT_PROMPTS["executor"])

    # ------------------------------------------------------------------
    # Validation and structured output
    # ------------------------------------------------------------------
    def validate_structured_output(self, role: ModelRole, model_id: str, prompt: str, raw_output: str, schema: type[T]) -> tuple[T, ModelResponse]:
        adapter = TypeAdapter(schema)
        if schema is str:
            parsed = raw_output
        else:
            json_text = extract_json_object(raw_output)
            parsed = adapter.validate_json(json_text)
        response = ModelResponse(
            role=role,
            model_id=model_id,
            prompt_hash=sha256_text(prompt),
            output_hash=sha256_text(raw_output),
            parsed=parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else {"value": parsed},
            prompt_text=prompt,
            raw_text=raw_output,
            token_in=count_tokens(prompt),
            token_out=count_tokens(raw_output),
        )
        return parsed, response

    # ------------------------------------------------------------------
    # Main completion entry point
    # ------------------------------------------------------------------
    def complete_structured(self, role: ModelRole, role_config: ModelRoleConfig, messages: list[ChatMessage], schema: type[T]) -> tuple[T, ModelResponse]:
        if not role_config.enabled or role_config.provider == "none":
            raise RuntimeError(f"model role is disabled: {role}")
        provider = self.providers.get(role_config.provider)
        if provider is None:
            raise RuntimeError(f"unsupported model provider: {role_config.provider}")
        active_messages = list(messages)
        estimated_out = role_config.max_completion_tokens or 2048
        limit = MODEL_CONTEXT_LIMITS.get(role_config.model, 128000)

        # Pre-sampling token check & automatic compaction / truncation trigger
        prompt_est = canonical_json([message.model_dump(exclude_none=True) for message in active_messages])
        estimated_in = count_tokens(prompt_est)
        if estimated_in + estimated_out > limit:
            active_messages = self._truncate_messages_to_limit(active_messages, limit - estimated_out)
            prompt_est = canonical_json([message.model_dump(exclude_none=True) for message in active_messages])
            estimated_in = count_tokens(prompt_est)
            if estimated_in + estimated_out > limit:
                raise ContextOverflowError(role_config.model, role_config.provider, estimated_in)

        prompt = prompt_est
        t_start = time.monotonic()
        last_error: Exception | None = None
        completion: ChatCompletion | None = None
        total_http_retries = 0
        schema_retries = 0
        pricing = self._pricing_table.get(role_config.model, {"input": 1.0, "output": 5.0})
        estimated_cost = (
            estimated_in / 1_000_000 * pricing["input"]
            + estimated_out / 1_000_000 * pricing["output"]
        )
        guard_decision = self.cost_guard.check(estimated_cost)
        if guard_decision == CostAction.BLOCK:
            raise CostExceededError(
                f"CostGuard blocked call: estimated ${estimated_cost:.4f} "
                f"(phase=${self.cost_guard.phase_spend:.4f}/${self.cost_guard.per_phase_max_usd}, "
                f"run=${self.cost_guard.run_spend:.4f}/${self.cost_guard.per_run_max_usd})"
            )
        if guard_decision == CostAction.WARN:
            logger.warning(
                "CostGuard spike warning: estimated $%.4f (rolling avg based)",
                estimated_cost,
            )
        self._emit_model_call_started(role, role_config)

        for retry_idx in range(max(1, role_config.max_retries + 1)):
            completion, http_retries = self._chat_with_retry(provider, active_messages, role_config, provider_key=role_config.provider)
            total_http_retries += http_retries
            try:
                parsed, response = self.validate_structured_output(role, completion.model_id, prompt, completion.content, schema)
                break
            except Exception as exc:
                last_error = exc
                schema_retries += 1
                # Record cost of failed attempt to prevent budget undercounting
                retry_usage = completion.usage
                retry_in = int(retry_usage.get("prompt_tokens") or 0)
                retry_out = int(retry_usage.get("completion_tokens") or 0)
                if retry_in > 0 or retry_out > 0:
                    if role_config.input_cost_per_m_tokens > 0 or role_config.output_cost_per_m_tokens > 0:
                        retry_cost = (retry_in / 1_000_000.0) * role_config.input_cost_per_m_tokens + (retry_out / 1_000_000.0) * role_config.output_cost_per_m_tokens
                    else:
                        retry_cost = calculate_cost(completion.model_id, retry_in, retry_out)
                    self.cost_guard.record(retry_cost)
                if retry_idx < role_config.max_retries:
                    active_messages.append(ChatMessage(role="assistant", content=completion.content))
                    active_messages.append(ChatMessage(
                        role="user",
                        content=(
                            f"Your previous response failed JSON parsing/schema validation with error:\n{exc}\n\n"
                            f"Please correct the JSON structure, ensure all required fields are present, "
                            f"and emit the valid JSON block only without any conversational wrapper."
                        )
                    ))
        else:
            assert last_error is not None
            raise last_error
        assert completion is not None
        elapsed_ms = int((time.monotonic() - t_start) * 1000)
        usage = completion.usage
        token_in = int(usage.get("prompt_tokens") or 0)
        token_out = int(usage.get("completion_tokens") or 0)
        cache_creation = int(usage.get("cache_creation_input_tokens") or 0)
        cache_read = int(
            usage.get("cache_read_input_tokens")
            or usage.get("cached_tokens")
            or ((usage.get("prompt_tokens_details") or {}).get("cached_tokens") if isinstance(usage.get("prompt_tokens_details"), dict) else 0)
            or 0
        )

        # Calculate cost: prefer per-role config pricing; fall back to pricing table
        if role_config.input_cost_per_m_tokens > 0 or role_config.output_cost_per_m_tokens > 0:
            cost_usd = (token_in / 1_000_000.0) * role_config.input_cost_per_m_tokens + (token_out / 1_000_000.0) * role_config.output_cost_per_m_tokens
        else:
            pricing = self._pricing_table.get(completion.model_id, {"input": 1.0, "output": 5.0})
            cached_rate = pricing.get("cached_input", pricing["input"])
            non_cached = max(0, token_in - cache_read)
            cost_usd = (
                non_cached / 1_000_000.0 * pricing["input"]
                + cache_read / 1_000_000.0 * cached_rate
                + token_out / 1_000_000.0 * pricing["output"]
            )

        # Record actual cost in CostGuard
        self.cost_guard.record(cost_usd)

        response = response.model_copy(
            update={
                "token_in": token_in,
                "token_out": token_out,
                "cost_usd": cost_usd,
                "latency_ms": elapsed_ms,
                "provider": role_config.provider,
                "http_retries": total_http_retries,
                "cache_creation_input_tokens": cache_creation,
                "cache_read_input_tokens": cache_read,
                "provenance": build_model_provenance(
                    backend=get_provider_metadata(role_config.provider).get("backend", role_config.provider),
                    model=completion.model_id,
                    terminal_reason="completed",
                    token_in=token_in,
                    token_out=token_out,
                    cost_usd=cost_usd,
                    latency_ms=elapsed_ms,
                    http_retries=total_http_retries,
                    schema_retries=schema_retries,
                    fallback_used=False,
                ),
            }
        )
        self.ledger.record(
            role=role,
            model_id=completion.model_id,
            token_in=token_in,
            token_out=token_out,
            cost_usd=cost_usd,
            latency_ms=elapsed_ms,
            cache_creation_input_tokens=cache_creation,
            cache_read_input_tokens=cache_read,
        )
        self._emit_model_call_finished(
            model_id=completion.model_id,
            token_in=token_in,
            token_out=token_out,
            cache_creation_tokens=cache_creation,
            cache_read_tokens=cache_read,
            cost_usd=cost_usd,
            latency_ms=elapsed_ms,
        )
        return parsed, response

    def complete_tool_call(
        self,
        role: ModelRole,
        role_config: ModelRoleConfig,
        messages: list[ChatMessage],
        tools: list[dict],
    ) -> tuple[dict[str, Any], ModelResponse]:
        if not role_config.enabled or role_config.provider == "none":
            raise RuntimeError(f"model role is disabled: {role}")
        provider = self.providers.get(role_config.provider)
        if provider is None:
            raise RuntimeError(f"unsupported model provider: {role_config.provider}")

        active_messages = list(messages)
        estimated_out = role_config.max_completion_tokens or 4096
        limit = MODEL_CONTEXT_LIMITS.get(role_config.model, 128000)

        # Pre-sampling token check & automatic compaction / truncation trigger
        prompt_est = canonical_json(
            {
                "messages": [message.model_dump(exclude_none=True) for message in active_messages],
                "tools": tools,
            }
        )
        estimated_in = count_tokens(prompt_est)
        if estimated_in + estimated_out > limit:
            active_messages = self._truncate_messages_to_limit(active_messages, limit - estimated_out)
            prompt_est = canonical_json(
                {
                    "messages": [message.model_dump(exclude_none=True) for message in active_messages],
                    "tools": tools,
                }
            )
            estimated_in = count_tokens(prompt_est)
            if estimated_in + estimated_out > limit:
                raise ContextOverflowError(role_config.model, role_config.provider, estimated_in)

        prompt = prompt_est
        t_start = time.monotonic()
        total_http_retries = 0

        # Cost guard estimation
        pricing = self._pricing_table.get(role_config.model, {"input": 1.0, "output": 5.0})
        estimated_cost = (
            estimated_in / 1_000_000 * pricing["input"]
            + estimated_out / 1_000_000 * pricing["output"]
        )
        guard_decision = self.cost_guard.check(estimated_cost)
        if guard_decision == CostAction.BLOCK:
            raise CostExceededError(
                f"CostGuard blocked tool call: estimated ${estimated_cost:.4f} "
                f"(phase=${self.cost_guard.phase_spend:.4f}/${self.cost_guard.per_phase_max_usd}, "
                f"run=${self.cost_guard.run_spend:.4f}/${self.cost_guard.per_run_max_usd})"
            )
        self._emit_model_call_started(role, role_config)

        if supports_native_tool_use(role_config.provider) and hasattr(provider, "chat_with_tools"):
            completion, http_retries = self._chat_with_retry(_NativeToolProviderWrapper(provider, tools), active_messages, role_config, provider_key=role_config.provider)
            total_http_retries += http_retries
        else:
            raise RuntimeError(f"provider {role_config.provider} does not support chat_with_tools")

        elapsed_ms = int((time.monotonic() - t_start) * 1000)
        usage = completion.usage
        token_in = int(usage.get("prompt_tokens") or 0)
        token_out = int(usage.get("completion_tokens") or 0)
        cache_creation = int(usage.get("cache_creation_input_tokens") or 0)
        cache_read = int(
            usage.get("cache_read_input_tokens")
            or usage.get("cached_tokens")
            or ((usage.get("prompt_tokens_details") or {}).get("cached_tokens") if isinstance(usage.get("prompt_tokens_details"), dict) else 0)
            or 0
        )

        if role_config.input_cost_per_m_tokens > 0 or role_config.output_cost_per_m_tokens > 0:
            cost_usd = (token_in / 1_000_000.0) * role_config.input_cost_per_m_tokens + (token_out / 1_000_000.0) * role_config.output_cost_per_m_tokens
        else:
            pricing = self._pricing_table.get(completion.model_id, {"input": 1.0, "output": 5.0})
            cached_rate = pricing.get("cached_input", pricing["input"])
            non_cached = max(0, token_in - cache_read)
            cost_usd = (
                non_cached / 1_000_000.0 * pricing["input"]
                + cache_read / 1_000_000.0 * cached_rate
                + token_out / 1_000_000.0 * pricing["output"]
            )

        self.cost_guard.record(cost_usd)

        decision = ToolCallAdapter(role_config.provider).parse(completion.content, tool_calls=completion.tool_calls)

        response = ModelResponse(
            role=role,
            model_id=completion.model_id,
            prompt_hash=sha256_text(prompt),
            output_hash=sha256_text(completion.content or canonical_json(completion.tool_calls)),
            parsed=decision,
            prompt_text=prompt,
            raw_text=completion.content,
            token_in=token_in,
            token_out=token_out,
            cost_usd=cost_usd,
            latency_ms=elapsed_ms,
            provider=role_config.provider,
            http_retries=total_http_retries,
            cache_creation_input_tokens=cache_creation,
            cache_read_input_tokens=cache_read,
            provenance=build_model_provenance(
                backend=get_provider_metadata(role_config.provider).get("backend", role_config.provider),
                model=completion.model_id,
                terminal_reason="completed",
                token_in=token_in,
                token_out=token_out,
                cost_usd=cost_usd,
                latency_ms=elapsed_ms,
                http_retries=total_http_retries,
                schema_retries=0,
                fallback_used=False,
            ),
        )

        self.ledger.record(
            role=role,
            model_id=completion.model_id,
            token_in=token_in,
            token_out=token_out,
            cost_usd=cost_usd,
            latency_ms=elapsed_ms,
            cache_creation_input_tokens=cache_creation,
            cache_read_input_tokens=cache_read,
        )
        self._emit_model_call_finished(
            model_id=completion.model_id,
            token_in=token_in,
            token_out=token_out,
            cache_creation_tokens=cache_creation,
            cache_read_tokens=cache_read,
            cost_usd=cost_usd,
            latency_ms=elapsed_ms,
        )

        return decision, response

    # ------------------------------------------------------------------
    # Streaming support
    # ------------------------------------------------------------------
    def stream(
        self,
        messages: list[ChatMessage],
        role_config: ModelRoleConfig,
        timeout_s: int = 120,
    ):
        """Stream a chat completion, yielding StreamDelta objects.

        Falls back to non-streaming if the provider does not expose a streaming
        endpoint or if the stream fails mid-flight.
        """
        from bagel.models.streaming import StreamDelta, stream_chat_completion

        provider = self.providers.get(role_config.provider)
        if provider is None:
            raise RuntimeError(f"unsupported provider: {role_config.provider}")

        endpoint = getattr(provider, "endpoint", None)
        api_key_env = getattr(role_config, "api_key_env", "")
        api_key = os.environ.get(api_key_env) or ""

        if not endpoint or not api_key:
            try:
                completion, _ = self._chat_with_retry(provider, messages, role_config, provider_key=role_config.provider)
                yield StreamDelta(text=completion.content, model_id=completion.model_id, finish_reason="stop")
            except Exception as exc:
                yield StreamDelta(text=f"[Error: {exc}]", model_id=role_config.model, finish_reason="error")
            return

        payload = {
            "model": role_config.model,
            "messages": [m.model_dump(exclude_none=True) for m in messages],
            "temperature": role_config.temperature,
            "max_completion_tokens": role_config.max_completion_tokens,
        }

        try:
            yield from stream_chat_completion(
                url=endpoint,
                api_key=api_key,
                payload=payload,
                timeout_s=timeout_s,
            )
        except Exception as exc:
            logger.warning("Stream failed, falling back to non-streaming: %s", exc)
            try:
                completion, _ = self._chat_with_retry(provider, messages, role_config, provider_key=role_config.provider)
                yield StreamDelta(text=completion.content, model_id=completion.model_id, finish_reason="stop")
            except Exception as inner_exc:
                yield StreamDelta(text=f"[Error: {inner_exc}]", model_id=role_config.model, finish_reason="error")


def extract_json_object(text: str) -> str:
    # 1. Clean markdown codeblocks anywhere in the text
    import re
    cleaned = text.strip()
    
    # Extract from ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1).strip()
    
    # Remove leading/trailing conversational text if backticks are gone but raw JSON is enclosed
    if not (cleaned.startswith("{") or cleaned.startswith("[")):
        match_raw = re.search(r"(\{.*\})", cleaned, re.DOTALL)
        if match_raw:
            cleaned = match_raw.group(1).strip()

    # 2. Fix trailing commas before braces or brackets (common LLM artifact)
    cleaned = re.sub(r",\s*([\]}])", r"\1", cleaned)

    try:
        json.loads(cleaned)
        return cleaned
    except json.JSONDecodeError:
        pass

    # 3. Fallback: Brace balancing parser
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("model output does not contain a JSON object")
    depth = 0
    in_string = False
    escaped = False
    for idx in range(start, len(cleaned)):
        char = cleaned[idx]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    candidate = cleaned[start : idx + 1]
                    # Also apply trailing comma fix to the candidate
                    candidate = re.sub(r",\s*([\]}])", r"\1", candidate)
                    try:
                        json.loads(candidate)
                        return candidate
                    except json.JSONDecodeError:
                        pass
    raise ValueError("model output contains an incomplete JSON object")
