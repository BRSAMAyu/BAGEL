# BAGEL v4 Final Experiment Protocol

This protocol is the binding standard for paper-facing BAGEL experiments. It
separates mechanism evidence from product evidence so that results remain
defensible under strict systems/ML review.

## Experiment Classes

### 1. Mechanism-Controlled Same-Model Comparisons

Purpose: isolate the effect of BAGEL's FIG, evidence matrix, probes, safe
revision, and anti-drift mechanisms.

Required controls:

- Same task set, same task order, same workspace seed, same test command.
- Same executor model for every in-process agent.
- Same iteration, wall-clock, tool-call, token, and dollar budgets.
- Paired reporting by task id, with McNemar / paired win-loss-tie statistics.
- Baselines such as `react`, `reflexion`, `claude_like`, and `openhands_like`
  are emulator baselines only. They must not be described as Claude Code or
  OpenHands product results.

Primary manifest:

```bash
python -m bagel.cli.main bench \
  --config configs/benchmarks/head_to_head_mechanism_v21.yaml \
  --model-config configs/live_multimodel_executor.yaml \
  --output runs/head_to_head_mechanism_v21_report.json
```

### 2. External CLI Black-Box Product Comparisons

Purpose: compare BAGEL CLI against real installed coding products such as
Claude Code or opencode as black boxes.

Required controls:

- Record exact CLI version, command, timeout, permission mode, and budget.
- Run each product in an isolated git workspace copied from the same base task.
- Record stdout/stderr, final diff, test stdout/stderr, return code, timeout,
  patch size, and final test result.
- Do not combine these rows with emulator rows in a single "same model" claim.
- If a product cannot use the same base model/provider, report it as a product
  comparison, not a mechanism-controlled same-model comparison.

Default black-box harness:

```bash
python scripts/run_external_cli_bench.py \
  --suite configs/benchmarks/head_to_head_mechanism_v21.yaml \
  --agents configs/external_cli_agents.yaml \
  --output runs/external_cli_claude_code_report.json \
  --limit 3 \
  --disk-limit-mb 20000
```

Claude Code was detected locally as `2.1.142 (Claude Code)` during setup. Other
external CLIs must be reported as unavailable unless `command -v` detects them
and the exact command is added to `configs/external_cli_agents.yaml`.

## Live Model Assignment

The default paper-facing live configuration is
`configs/live_multimodel_executor.yaml`:

- Executor: MiniMax `MiniMax-M2.7`
- Primary committee/auditor: GLM `glm-5.1`
- Adversarial committee/auditor: DeepSeek `deepseek-v4-pro`

Token and cost pressure should be allocated from largest to smallest workload:
MiniMax first, GLM second, DeepSeek third. Per-model concurrency must not exceed
5. GLM has higher priority than DeepSeek for committee use.

## Preflight Gates

Before any long run:

```bash
python -m bagel.cli.main experiment-readiness --require-live-llm
python scripts/run_real_llm_smoke.py \
  configs/minimax_executor.yaml \
  configs/glm_executor.yaml \
  configs/deepseek_executor.yaml \
  --output runs/real_llm_smoke.json
```

If any provider fails, do not start full experiments. Record the provider error
and either wait for quota reset or remove that provider from the specific run
with an explicit deviation note.

## Data Integrity

Every accepted run must retain:

- The benchmark manifest.
- The runtime/model config.
- The git commit hash and dirty-worktree summary.
- The event store or external CLI logs.
- The final patch/diff.
- The final report JSON.
- A checkpoint file while the run is incomplete.

Long-running jobs must use checkpointed runners. If interrupted, resume from the
checkpoint rather than restarting completed task-agent pairs.

## Storage Discipline

Long runs must enforce disk limits:

- Keep `runs/` out of git.
- Remove copied workspaces after completed in-process benchmark runs.
- External CLI runs enforce `--disk-limit-mb`; exceeding the limit aborts before
  the next task.
- Never copy the whole BAGEL repo for generated diagnostic tasks.

## Reporting Rules

Paper tables must have separate sections:

1. Mechanism same-model comparisons.
2. Ablations.
3. External CLI product comparisons.
4. Cost/latency curves.
5. Failure taxonomy and negative controls.

Claims must be scoped to the experiment class. A result from
`claude_like_emulator` supports "Plan-Act-Test emulator" claims only; a result
from `claude_code_blackbox` supports "Claude Code product" claims only.
