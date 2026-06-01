# ICLR Experiment Hardening Plan

This note is the execution checklist for making the BAGEL theory experiments
auditable under a strict ICLR-style review.

## Fixed In This Pass

1. Hard timeout boundary
   - `ExperimentRunner` now runs task-agent pairs in a killable child process by
     default.
   - Thread timeout remains available only through
     `BAGEL_EXPERIMENT_INLINE_RUNNER=1` for unit tests and debugging.
   - Windows uses multiprocessing `spawn`; long-running scripts must keep all
     executable work under `if __name__ == "__main__"`.

2. BAGELfull budget fairness
   - `AgentConfig.budget_iterations` now caps BAGEL runtime iterations.
   - Runtime-backed ablations inherit the same per-agent budget path.
   - `performance_mode` caps volatility re-execution, probe count, and repair
     tool calls for expensive SWE-style pilots.

3. Token and wall-clock controls
   - Runtime config supports `max_repair_tool_calls`,
     `tool_loop_timeout_seconds`, `enable_no_progress_early_stop`, and
     `max_consecutive_no_improve_iterations`.
   - BAGELfull repair loops now use these caps instead of inheriting unbounded
     tool-loop behavior from the global wall-time budget.

4. Review-grade experiment sidecars
   - Each suite writes `manifest.json`, `task_records.jsonl`,
     `failures.jsonl`, and `costs.jsonl` next to the aggregate report.
   - Sidecars record timeout, exit reason, token usage, cost, iterations, tool
     calls, patch size, report path, event path, and checkpoint resume status.

5. Ablation matrix consistency
   - The canonical mechanism ablation matrix now contains 13 variants:
     `bagel_full`, `bagel_no_precommit`, `bagel_no_fig`, `bagel_no_probe`,
     `bagel_no_safe_revision`, `bagel_no_shadow_audit`,
     `bagel_no_omitted_audit`, `bagel_no_omitted_belief`,
     `bagel_no_heterogeneous_audit`, `bagel_no_counterfactual_priming`,
     `bagel_no_adversarial_probes`, `bagel_random_probe`, and
     `bagel_linear_evidence`.
   - `bagel_no_precommit` now uses a direct local-retry control path instead of
     silently running BAGEL with one iteration.
   - `bagel_no_fig` now disables graph-mediated recovery pressure, shadow
     projection, omitted-belief admission, heterogeneous triggers, and probes;
     it is no longer equivalent to `bagel_no_probe`.

6. May 31 runtime hang incident
   - Root cause: `ModelGateway._chat_with_retry()` could acquire a provider
     semaphore and return after a successful `provider.chat()` without
     releasing it. Runtime-backed BAGEL agents reuse one `ModelGateway`, so the
     default four-slot semaphore could be exhausted after four successful API
     calls. Simple baselines were less exposed because they often create fresh
     gateways and make fewer calls per run.
   - Fix: semaphore release is now guaranteed in a `finally` block, and
     `tests/test_model_gateway.py` contains a regression test that forces
     provider concurrency to one and verifies two successful calls cannot
     deadlock.
   - Runner hardening: DeepSeek and GLM long-run scripts now use
     `run_agent_with_process_timeout()` rather than thread-only joins, so a
     stuck runtime is killed and recorded as a timeout row.
   - Runtime hygiene: known slow emulator baselines (`reflexion`,
     `fixed_multi_agent`, `claude_like`) default to a 120 second cap unless an
     explicit `timeout_seconds` override is set on the agent.
   - Secret hygiene: GLM scripts now read `GLM_API_KEY` from the environment or
     `.env` rather than embedding credentials in source.

7. SWE-bench oracle localization removal
   - `metadata.gold_patch` and raw `patch` are now treated as oracle metadata.
   - The in-process runner no longer derives target files from gold patches by
     default. Controlled diagnostics must explicitly set
     `metadata.allow_gold_patch_target_files=true` if they are intentionally
     measuring oracle localization.
   - Public SWE-bench reports must be generated through the standard prediction
     format and official harness path described in
     `docs/experiments/swebench_standardization_plan.md`.

## ICLR Acceptance Criteria

The final paper tables should not be generated from an ad hoc run. A valid run
must satisfy all items below:

1. Reproducibility
   - Every report has a manifest with git SHA, platform, Python version, model
     role config, runtime budget, probe budget, task IDs, and agent configs.
   - Every run has a corresponding row in `task_records.jsonl`.
   - Every timeout/error has a row in `failures.jsonl`.

2. Budget parity
   - BAGELfull and all BAGEL ablations use the same `budget_iterations`.
   - Same-model baselines use the same executor model and comparable retry
     budget.
   - Report token usage as `token_in`, `token_out`, `token_cost`, and
     `model_cost_usd`, not only success rate.

3. Mechanism isolation
   - Mechanism-dev tasks may expose controlled metadata only for the designated
     mechanism validation row.
   - Public-facing and head-to-head baselines must strip oracle repair hints.
   - Each ablation must map to one named theoretical component and record an
     `ablation_note`.

4. Statistical reporting
   - Main tables report paired win/loss/tie against BAGELfull.
   - McNemar tests require paired task outcomes and should be omitted or marked
     underpowered below five paired observations.
   - Report confidence intervals for success rate and cost-to-success.

5. Cost and quality frontier
   - Primary claim should be success per token and success per wall-clock time,
     not success rate alone.
   - BAGELfull must show whether extra deliberation is converting failures into
     verified fixes; wasted retry ratio and no-progress early stops should be
     reported.

## Recommended Run Order

1. Mechanism smoke
   - Run the 6-task mechanism suite with all 13 ablations.
   - Use this to verify mechanism signatures and sidecar completeness.

2. Diagnostic 21
   - Run `scripts/run_glm_ablation_21tasks.py` or equivalent provider script.
   - Keep `BAGEL_GLM_PER_RUN_TIMEOUT` explicit in the shell environment.

3. Same-model head-to-head
   - Compare `bagel_full`, `single_pass`, `react`, `reflexion`,
     `fixed_multi_agent`, `codex_like`, `claude_like`, and `openhands_like`.
   - Use identical executor model and per-run timeout.

4. SWE-style pilot
   - Use `configs/swebench_verified_executor.yaml` for the efficient profile.
   - Promote only runs with complete sidecars into paper-facing aggregates.

## Stop-Ship Conditions

Do not use a run for claims if any of these are true:

1. The suite lacks a manifest or task sidecar.
2. BAGELfull ran with a larger iteration budget than its ablations.
3. A timeout was produced by thread join rather than a killable process.
4. An ablation has the same effective runtime switches as another ablation.
5. Oracle metadata was exposed to public head-to-head baselines.
6. A Windows run was started from a script with top-level experiment execution.
7. A report predates the May 31 semaphore fix and contains runtime-backed
   BAGEL rows without process-level timeout evidence.
8. A live-provider report has zero model cost and no model identity/provenance
   metadata unless it is explicitly labelled as a mock/deterministic run.
9. A SWE-bench run used `gold_patch`, raw `patch`, or derived target files from
   those answer patches outside an explicitly labelled oracle diagnostic.
