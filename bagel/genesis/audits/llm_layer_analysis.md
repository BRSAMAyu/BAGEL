# BAGEL LLM Interaction Layer -- Deep Analysis

Audit date: 2026-05-28

---

## 1. Architecture Overview

The LLM interaction layer is organized into four layers:

```
Runtime (runtime.py)
  -> Agent Layer (model_executor.py, tool_augmented_executor.py)
    -> ModelGateway (gateway.py)
      -> Providers (claude_provider.py, openai_provider.py, minimax [inline], glm [inline], ollama_provider.py)
        -> Raw HTTP (urllib.request, no SDK dependencies)
```

Key files:

| File | Role |
|------|------|
| `bagel/models/gateway.py` | Central gateway: structured output, cost tracking, retry logic, prompt registry |
| `bagel/models/router.py` | Risk-based model routing (zero LLM calls) |
| `bagel/models/prompts.py` | Legacy prompt registry with versioned hashes |
| `bagel/models/providers/claude_provider.py` | Anthropic Claude API (with prompt caching) |
| `bagel/models/providers/openai_provider.py` | OpenAI-compatible APIs (GPT, DeepSeek) |
| `bagel/models/providers/ollama_provider.py` | Local Ollama models |
| `bagel/agents/model_executor.py` | Model-backed executor for belief/action proposals |
| `bagel/aci/tool_augmented_executor.py` | Multi-step tool-use executor with context compression |
| `bagel/aci/context_manager.py` | Phase-based context window management |
| `bagel/runtime_budget.py` | Token budget partitioning (executor vs. meta) |
| `bagel/memory/working_memory.py` | Step-level history tracking for tool-use turns |

---

## 2. ModelGateway (`gateway.py`)

### 2.1 Prompt / Message Construction

Messages are constructed as `ChatMessage` objects (Pydantic model with `role`, `content`, `name` fields). The `complete_structured` method receives a `list[ChatMessage]` and a Pydantic schema type. Typical call pattern from `model_executor.py`:

```python
messages = [
    ChatMessage(role="system", content=EXECUTOR_SYSTEM),
    ChatMessage(role="user", content=json.dumps(stable_prompt, ensure_ascii=False)),
    ChatMessage(role="user", content=json.dumps(volatile_prompt, ensure_ascii=False)),
]
belief, response = self.gateway.complete_structured(
    "executor", self.role_config, messages, BeliefCommit,
)
```

The gateway hashes the full prompt as `canonical_json([message.model_dump() for message in messages])` and stores it on the `ModelResponse.prompt_hash` field. The prompt text is also preserved verbatim on `ModelResponse.prompt_text` for reproducibility.

**Prompt structure pattern**: Messages are split into a stable part (task spec, contract, field constraints) and a volatile part (FIG context, belief state, feedback). This separation is designed to benefit prompt caching by keeping the stable prefix constant across retries.

### 2.2 Structured Output Parsing

The `validate_structured_output` method:
1. Passes raw LLM text through `extract_json_object()` which handles markdown code blocks, trailing commas, and brace-balanced extraction
2. Validates against the provided Pydantic schema via `TypeAdapter(schema).validate_json()`
3. Returns both the parsed object and a `ModelResponse` with hashes

### 2.3 Streaming

**Current state: No streaming support.** All providers set `"stream": False`. The `ChatCompletion` model returns a single `content` string. There is no streaming infrastructure, no SSE parser, and no chunk accumulator.

### 2.4 Prompt Caching

**Claude provider only, partially implemented.**

In `claude_provider.py`:
- Detects Claude models by name pattern (claude-3, claude-sonnet, claude-opus, claude-haiku)
- System prompts are sent as content blocks with `cache_control: {"type": "ephemeral"}`
- User/assistant messages with content >1000 characters get `cache_control: {"type": "ephemeral"}`
- Sets `anthropic-beta: prompt-caching-2024-07-31` header

**Gaps:**
- No cache hit tracking: the `usage` mapping extracts `input_tokens`/`output_tokens` but does NOT extract `cache_creation_input_tokens` or `cache_read_input_tokens` from the Anthropic response
- No caching for OpenAI (which supports automatic prefix caching on its server side, but no explicit cache control headers are sent)
- No caching for MiniMax or GLM providers
- The cache control is applied to messages >1000 chars, but there is no strategic placement of cache breakpoints (e.g., at the boundary between stable and volatile prompts)

### 2.5 Cost Tracking

**RunCostLedger** (`gateway.py`):
- Accumulates entries capped at 10,000: `(role, model_id, token_in, token_out, cost_usd, latency_ms)`
- `total_cost`, `total_tokens_in`, `total_tokens_out`, `by_role()` aggregation
- Pricing table covers: claude-sonnet-4-6, claude-opus-4-7, claude-haiku-4-5, gpt-4o, gpt-4o-mini, deepseek-chat, MiniMax-M2.7, glm-5.1, mock
- Per-role custom pricing supported via `ModelRoleConfig.input_cost_per_m_tokens` / `output_cost_per_m_tokens`
- **Token counting issue**: In `validate_structured_output`, tokens are estimated as `len(text.split())` (whitespace split) as a fallback, but real providers report actual token counts which overwrite these estimates

**Runtime-level tracking** (`runtime.py`):
- `_model_token_total` and `_model_cost_total` accumulate across the entire run
- `TokenBudgetPartition` splits tokens into executor budget (70%) and meta budget (30% for auditors, probes, summarizers)
- Budget checks halt iterations when exhausted

### 2.6 Retry / Error Handling

**Schema validation retry loop** in `complete_structured`:
```
for retry_idx in range(max(1, max_retries + 1)):
    completion = provider.chat(active_messages, role_config)
    try:
        parsed, response = self.validate_structured_output(...)
        break
    except Exception:
        active_messages.append(ChatMessage(role="assistant", content=completion.content))
        active_messages.append(ChatMessage(role="user", content="Your previous response failed JSON parsing..."))
```

Key behaviors:
- Retries up to `max_retries` times (default: 2, so 3 total attempts)
- Appends the failed assistant response and a correction prompt to the message list
- On final failure, raises the last validation exception
- No exponential backoff, no rate-limit handling, no HTTP 429/529 retry

**Provider-level error handling** (all providers):
- `HTTPError`: reads body, raises `RuntimeError` with status code and truncated body
- `URLError`: raises `RuntimeError` with reason
- `TimeoutError`: raises `RuntimeError` with timeout duration
- No retry at the provider level -- all retries are at the gateway schema-validation level only

**Agent-level fallback** (`model_executor.py`):
- `allow_deterministic_fallback: bool = True` -- if the LLM call fails entirely, falls back to `DeterministicExecutor`
- The fallback produces schema-valid but trivial outputs (empty patches, generic beliefs)

### 2.7 Multi-Model Routing

**ModelRouter** (`router.py`):
- Risk-based routing using `TaskAnalysis` with weighted scoring:
  - file_count (15%), cyclomatic_complexity (20%), touches_public_api (25%), is_blame_hotspot (15%), dependency_depth (25%)
- Hard-coded HIGH_RISK_PATTERNS: payment, auth, migration, config, etc.
- Three tiers: `fast` (risk < 0.3), `medium` (0.3-0.7), `strong` (> 0.7)
- Tier-to-role mapping: fast -> executor, medium -> primary_auditor, strong -> adversarial_auditor
- **Not wired into the runtime**: `ModelRouter` is defined but `BagelRuntime` does not use it. The runtime uses fixed role configs from `BagelConfig.models` dict.

**Provider resolution** in `ModelGateway.__init__`:
- Lazy imports for claude, openai, ollama providers (graceful degradation if SDK missing)
- MiniMax and GLM providers are built inline in gateway.py
- Provider lookup: `self.providers.get(role_config.provider)` -- raises RuntimeError if provider is missing

### 2.8 Tool Use / Function Calling

**Not implemented via native API tool use.** Instead:
- `ToolAugmentedExecutor` implements a custom ReAct loop:
  1. Sends available tool descriptions as part of the prompt
  2. Asks the model to output a `StepDecision` JSON: `{thought, tool, args}`
  3. Parses the tool name, executes it, appends result to `WorkingMemory`
  4. Continues for up to `max_tool_calls` (default: 10)
  5. When the model outputs `tool: "finish"`, the `args` are validated as `ActionProposal`
- No Anthropic tool_use / OpenAI function_calling API features are used
- No parallel tool calls

---

## 3. Context Organization

### 3.1 System Prompt Organization

Five role-specific default system prompts are defined in `ROLE_DEFAULT_PROMPTS`:
- **executor**: Emits schema-valid JSON, requires explicit/falsifiable beliefs
- **primary_auditor**: Examines Shadow Fingerprint Graph
- **adversarial_auditor**: Stress-tests beliefs via counter-examples
- **summarizer**: Produces event summaries
- **report_writer**: Produces final reports from full trace

All prompts end with "Emit schema-valid JSON with [role-specific output]."

The executor also has a dedicated `EXECUTOR_SYSTEM` constant in `model_executor.py` (identical to the gateway's executor prompt).

### 3.2 Prompt Anatomy in Practice

For `propose_initial_belief`:
```
[System] EXECUTOR_SYSTEM (3 lines)
[User]   stable_prompt: task JSON + contract + field_constraints + allowed_values + minimal_valid_shape
[User]   volatile_prompt: fig_context (existing beliefs)
```

For `propose_repair_action`:
```
[System] EXECUTOR_SYSTEM
[User]   stable_prompt: task JSON + workspace_files + allowed_values + minimal_valid_shape + contract
[User]   volatile_prompt: belief JSON + feedback JSON + counterfactual_priming + risk_guidance + fig_context
```

For tool-augmented repair (`propose_repair_with_tools`):
```
[System] "You are a tool-use coding executor inside BAGEL-Coder."
[User]   prompt: task JSON + belief JSON + tools_available + history + context + instruction
```

### 3.3 Context Compression / Summarization

**ToolAugmentedExecutor implements dynamic sliding-window compression:**
- Trigger: history string >200,000 characters AND >=3 steps
- Strategy: summarize all but the last 2 steps via an LLM call (schema: `str`)
- The summarization prompt: "Summarize the following tool execution history of a coding agent..."
- Fallback: truncate old step outputs to 500 chars with a truncation marker
- Compression happens inline during the ReAct loop, consuming an additional LLM call

**ContextManager** provides phase-based context windows:
- `localization`: findings list, capped at 3000 chars
- `belief_proposal`: error history, capped at 2000 chars
- `patch_generation`: findings + cached file contents (each file capped at 1500 chars, total 4000 chars)
- `verification`: error status, capped at 2000 chars
- Error history limited to 5 entries (FIFO eviction)

### 3.4 Counterfactual Priming

Two mechanisms for belief revision:
1. **Template-based**: `COUNTERFACTUAL_PRIMING_TEMPLATE` -- parameterized with belief_id, old_claim, new_claim, reason
2. **JSON-based**: `counterfactual_priming_prompt()` -- canonical JSON with instruction, belief_id, revised_claim, context

Both are included in the repair prompt to guide the model toward localized, topology-preserving revisions.

---

## 4. Provider Layer

### 4.1 Supported Providers

| Provider | File | API Format | Auth | Streaming |
|----------|------|-----------|------|-----------|
| Claude | `providers/claude_provider.py` | Anthropic Messages API | `x-api-key` header | No |
| OpenAI | `providers/openai_provider.py` | OpenAI Chat Completions | `Bearer` token | No |
| MiniMax | Inline in `gateway.py` | OpenAI-compatible | `Bearer` token | No |
| GLM | Inline in `gateway.py` | OpenAI-compatible | `Bearer` token | No |
| Ollama | `providers/ollama_provider.py` | Ollama native `/api/chat` | None (local) | No |
| Mock | Inline in `gateway.py` | None | None | No |

### 4.2 API Call Implementation

All providers use `urllib.request` (Python stdlib). No SDK dependencies.

**Synchronous, blocking HTTP calls:**
```python
with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
    raw = json.loads(response.read().decode("utf-8"))
```

- Timeout: configurable via `ModelRoleConfig.timeout_seconds` (default: 120s)
- No connection pooling, no HTTP/2, no async support
- No request/response logging at the provider level (logged at the gateway level via `ModelResponse`)

### 4.3 Token Counting and Cost

| Provider | Token Source |
|----------|-------------|
| Claude | `usage.input_tokens` / `usage.output_tokens` |
| OpenAI | `raw.usage.prompt_tokens` / `raw.usage.completion_tokens` |
| MiniMax | `raw.usage.prompt_tokens` / `raw.usage.completion_tokens` |
| GLM | `raw.usage.prompt_tokens` / `raw.usage.completion_tokens` |
| Ollama | `raw.prompt_eval_count` / `raw.eval_count` |
| Mock | Hardcoded `1` / `1` |

**Token estimation fallback**: When providers report zero tokens, the gateway falls back to `len(text.split())` which is a rough approximation (typically underestimates by 25-40% for code).

---

## 5. Key Findings

### 5.1 Prompt Caching -- Current State

**Only Claude has explicit cache control.** The implementation:
- Applies `cache_control: {"type": "ephemeral"}` to system prompts and messages >1000 chars
- Does NOT extract cache-related usage metrics from the response
- Does NOT place cache breakpoints strategically between stable/volatile prompt sections
- No caching awareness for any other provider

### 5.2 Token Optimization Opportunities

1. **Stable/volatile prompt separation is underutilized**: The executor prompts split content into stable and volatile `user` messages, but both are sent as separate `user` turns. For Claude caching, the stable prefix should be in the system message or early turns that remain constant across calls within a run.

2. **File content inclusion**: `_read_target_files` includes full file contents (capped at 20,000 chars per file). For large repos, this can dominate the prompt. No AST-aware summarization or selective inclusion.

3. **Working memory compression threshold is too high**: The 200,000 char (~50k token) compression trigger in `ToolAugmentedExecutor` means the history can consume most of the context window before compression kicks in. A lower threshold (e.g., 50k chars) would leave more room for the task prompt.

4. **ContextManager token budgets are conservative**: 4000 chars for patch_generation is very tight. The file cache at 1500 chars per file provides limited visibility.

5. **Retry overhead**: On schema validation failure, the failed response is appended to the message history, growing the context. For `max_retries=2`, this adds up to 2 failed responses to the conversation.

6. **Redundant JSON serialization**: Both `stable_prompt` and `volatile_prompt` are `json.dumps()` of dicts, then sent as separate `user` messages. The model sees double-serialized JSON in some cases.

### 5.3 Context Window Management Strategy

Current strategy:
- **Hard limit**: `max_tokens=200,000` at runtime level
- **Budget partition**: 70% executor, 30% meta (auditors/probes)
- **Phase-based windows**: ContextManager provides 2k-4k char windows per phase
- **Dynamic compression**: History compression at 200k chars in tool-use loop
- **No explicit context window tracking**: The system does not know the model's actual context limit or how close it is to the limit before sending a request

### 5.4 Error Recovery and Retry Mechanism

| Layer | Mechanism | Coverage |
|-------|-----------|----------|
| Gateway | Schema validation retry (up to `max_retries+1`) | JSON parse errors, schema violations |
| Gateway | Provider lookup error | Missing provider raises RuntimeError |
| Provider | HTTP error catching | 4xx/5xx errors -> RuntimeError |
| Provider | Timeout handling | `TimeoutError` -> RuntimeError |
| Agent | Deterministic fallback | `allow_deterministic_fallback` produces trivial but valid output |
| Runtime | Budget exhaustion | Token budget, wall time, tool call count |

**Missing:**
- No exponential backoff or jitter
- No rate limit (429) handling
- No HTTP 5xx retry at provider level
- No circuit breaker pattern
- No request deduplication
- No graceful degradation from strong model to fast model

### 5.5 API Call Characteristics

- **All calls are synchronous and blocking** -- the entire runtime is synchronous
- **No async/await anywhere** in the LLM layer
- **No streaming** -- all responses are returned as complete strings
- **No parallel model calls** -- even when multiple auditors run, they are sequential
- **HTTP client**: `urllib.request` (no connection pooling, no keep-alive, no HTTP/2)
- **No SDK dependencies**: All providers are implemented via raw HTTP

---

## 6. ModelRoleConfig Schema

```python
class ModelRoleConfig(StrictBaseModel):
    provider: Literal["none", "minimax", "glm", "mock", "claude", "openai", "ollama"]
    model: str                       # e.g., "MiniMax-M2.7", "claude-sonnet-4-6"
    enabled: bool = False
    api_key_env: str                 # env var name for API key
    base_url: str                    # API endpoint
    temperature: float = 1.0
    top_p: float = 0.95
    max_completion_tokens: int = 2048
    timeout_seconds: int = 120
    max_retries: int = 2
    allow_deterministic_fallback: bool = True
    reasoning_split: bool = True     # MiniMax-specific
    input_cost_per_m_tokens: float = 0.0
    output_cost_per_m_tokens: float = 0.0
```

Roles are configured via `BagelConfig.models: dict[str, ModelRoleConfig]`. The five model-backed roles are: `executor`, `primary_auditor`, `adversarial_auditor`, `summarizer`, `report_writer`.

---

## 7. Data Flow: End-to-End LLM Call

```
1. BagelRuntime.run_task()
   |
2. ModelBackedExecutor.propose_initial_belief(task, fig)
   |  Constructs: [system, user(stable), user(volatile)]
   |
3. ModelGateway.complete_structured("executor", config, messages, BeliefCommit)
   |  Hashes prompt -> canonical_json
   |  Resolves provider from config
   |
4. For each retry attempt (max_retries + 1):
   |  a) Provider.chat(messages, config)
   |     -> urllib.request.urlopen(endpoint, payload)
   |     -> ChatCompletion(content, raw_response, model_id, usage)
   |  b) validate_structured_output(role, model_id, prompt, content, schema)
   |     -> extract_json_object(content)
   |     -> TypeAdapter(schema).validate_json(json_text)
   |  c) On failure: append failed response + correction prompt to messages
   |
5. Record cost in RunCostLedger
   |  Record tokens in TokenBudgetPartition
   |
6. Return (parsed_object, ModelResponse)
   |
7. Runtime._record_model_calls()
   -> Writes prompt_text and raw_text to disk
   -> Updates runtime cost/token totals
   -> Emits ModelCallRecorded event to SQLite event store
```

---

## 8. Role Context Isolation

Each model role is restricted to a specific data view:

| Role | Allowed Context |
|------|----------------|
| executor | `active_fig_slice` |
| primary_auditor | `shadow_graph` |
| adversarial_auditor | `shadow_graph` |
| arbiter | `evidence_matrix` |
| summarizer | `event_summary` |
| report_writer | `full_trace` |

Validation is implemented via `ModelGateway.validate_role_context(role, context_type)` but this is a static check that must be called explicitly -- it is not enforced at the gateway level.

---

## 9. Summary of Gaps and Recommendations

### Critical Gaps

1. **No async support**: All LLM calls block the main thread. For heterogeneous audit (primary + adversarial), the calls run sequentially even though they are independent.

2. **No streaming**: Large completions must be fully generated before any processing begins. For long patches, this adds significant latency.

3. **No HTTP-level retry**: 429 rate limits and 5xx server errors are not retried at the provider level. Only schema-validation failures trigger retries.

4. **Cache metrics not tracked**: Claude prompt caching is implemented but cache hit rates are not measured, making it impossible to verify effectiveness.

5. **ModelRouter not wired**: The risk-based routing logic exists but is not used by the runtime.

### Optimization Opportunities

1. **Async provider layer**: Replace `urllib.request` with `httpx` (async) or `aiohttp`. Enable parallel auditor calls.

2. **Streaming support**: Add SSE parsing for OpenAI and Anthropic streaming. Use for long completions (patches, summaries).

3. **Strategic cache breakpoints**: For Claude, place cache_control at the stable/volatile boundary. Track `cache_read_input_tokens` to measure savings.

4. **Lower compression threshold**: Reduce the 200k char trigger to ~50k in ToolAugmentedExecutor.

5. **Token-aware prompt construction**: Before sending, estimate token count and truncate/summarize if approaching the model's context limit.

6. **HTTP-level retry with backoff**: Add retry with exponential backoff for 429 and 5xx at the provider level.

7. **Wire ModelRouter**: Connect the risk-based router to the runtime so that tasks are automatically routed to appropriate model tiers.

8. **Native tool use APIs**: Replace the custom ReAct loop with Anthropic/OpenAI native function calling for better reliability and lower token usage.
