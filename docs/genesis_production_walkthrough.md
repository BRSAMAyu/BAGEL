# Hardening & Optimization Walkthrough

We have successfully completed all waves of the **BAGEL-Coder Production Hardening & Optimization Plan**, bringing the system's reliability, safety, and efficiency to Claude Code standard.

## Phase 2: Comprehensive Audit & Remediation (Completed)

Following a rigorous, adversarial deep audit of all production-hardening features on branch `feat/benchmarks-v2`, we successfully executed critical remediations to eliminate all sandbox escapes, wiring gaps, and schema mismatches.

### 1. Unified Interface and Schema Wiring
- **Pydantic Schema Realization:** Resolved Pydantic validation errors in Claude and OpenAI provider response paths by adding the missing `tool_calls` attribute to the `ChatCompletion` schema and adding cache metrics fields (`cache_creation_input_tokens`, `cache_read_input_tokens`) to `ModelResponse` in [gateway.py](file:///Users/a/code/BAGEL/bagel/models/gateway.py).
- **Native Tool Calling:** Implemented the `complete_tool_call` method in `ModelGateway` to handle OpenAI-compatible native function calls and adapt them to the internal `StepDecision` representation.
- **Cache Token Pricing:** Updated the cost calculation inside `complete_structured` and `calculate_cost` to dynamically load overridden pricing from `pricing.yaml` and correctly factor in read-cache discounts (e.g., yielding `1.65` USD rather than `3.00` USD for Claude cached calls).
- **OpenAI NameError Resolution:** Eliminated the unbound local variable `message` crash in `OpenAIProvider.chat` by binding choices correctly.

### 2. Sandbox Escape Prevention & Policy Hardening
- **Chained Command Segment Protection:** Upgraded `ToolPolicyEngine.check_command` in [tool_policy.py](file:///Users/a/code/BAGEL/bagel/security/tool_policy.py) to split inputs using shell operators (`&&`, `||`, `;`, `|`, `&`) and check all individual segments against policy allow/block lists before execution.
- **Python Isolated/Ignore-Env Flag Defense:** Hardened `_check_python_inline` in [command_runner.py](file:///Users/a/code/BAGEL/bagel/sandbox/command_runner.py) to inspect arguments starting with a single dash (`-`) and block isolated flags (`-I`, `-E`, `-s`) which ignore `PYTHONPATH`, while safely allowing double-dashed options such as `--tb=short`.
- **Direct Script Validation:** Enhanced `_check_shell_script_contents` in [command_runner.py](file:///Users/a/code/BAGEL/bagel/sandbox/command_runner.py) to run script content validation and block list scanning for directly executed relative scripts (e.g., `./script.sh`), not just scripts explicitly wrapped in `bash` or `sh`.
- **Unified Diff Path Traversal Shield:** Upgraded unified patch validation (`_validate_patch`) in [command_runner.py](file:///Users/a/code/BAGEL/bagel/sandbox/command_runner.py) to intercept absolute paths starting directly at the very first index of the patch string (preventing index-0 header traversal).
- **Sentinel Sandboxing:** Swapped raw `subprocess.run(shell=True)` host executions inside Sentinel `_execute_verify` phase in [runtime.py](file:///Users/a/code/BAGEL/bagel/genesis/runtime.py) with `self._bagel.sandbox.run_command`, guaranteeing that task verification runs securely inside the sandbox.

### 3. Interactive Permission Manager Integration
- **Context Gating:** Wired the interactive `PermissionManager` (handling `YOLO`/`ASK` prompt logic) into `BagelRuntime` and its micro-loop `ExecutionContext.for_runtime`, ensuring tool calls respect REPL/TUI modes.
- **CLI/TUI Wiring:** Swapped initialization order in TUI [app.py](file:///Users/a/code/BAGEL/bagel/cli/tui/app.py) and REPL [repl.py](file:///Users/a/code/BAGEL/bagel/cli/chat/repl.py) to instantiate the permission manager first and pass it to `BagelRuntime`.

---

## Verification Results

### Automated Test Suite
All **588 unit, integration, safety, and sandbox tests** pass synchronously in **17.33 seconds**:
```bash
.venv/bin/pytest
```
Outputs:
- **588 passed in 17.33s**
- Includes 156 targeted production-grade tests covering all sandbox containment, prompt caching headers, JSON extraction, path boundary safety, shell segment validation, and sliding-window summarization.
