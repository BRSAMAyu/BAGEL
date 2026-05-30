# Benchmark Fairness Audit

Date: 2026-05-30

## Status

The pre-fix GLM head-to-head artifact at `runs/glm_head_to_head_v21/combined_report.json`
must be treated as tainted data. It is useful for debugging the harness, but it
must not be used as paper evidence.

The post-fix BAGEL-only controlled validation artifact at
`runs/glm_bagel_only_all6_after_fixes/combined_report.json` is valid only as an
internal mechanism validation run. It is not a fair head-to-head result because
the mechanism-development suite intentionally carries oracle metadata used to
test BAGEL's internal repair path.

## Root Causes Found

1. Concurrent shard cleanup deleted active run workspaces.
   `ExperimentRunner` previously scanned shared `runs/run_*` directories and
   removed every `workspace` directory after each result. With concurrent shards,
   one shard could delete another shard's active BAGEL workspace, producing
   spurious `No such file or directory`, git index lock, and empty pytest
   failures.

2. Patch application rejected already-present patches.
   `LocalSandbox.apply_patch()` treated a failed `git apply` as fatal even when
   reverse-check showed the patch was already present in the workspace.

3. Sandbox implementation artifacts polluted diffs.
   Network-containment files under `.sandbox_containment/` could enter the
   workspace diff and be flagged as forbidden files.

4. Provider-generated absolute workspace paths were counted as agent failures.
   Some model outputs used absolute paths for files inside the run workspace.
   The sandbox now normalizes workspace-local absolute patch paths and still
   rejects paths outside the workspace.

5. Mechanism suites carry answer metadata.
   `metadata.repair_patch`, expected faulty belief labels, probe labels, and
   naive-control patches are legitimate for controlled mechanism validation, but
   they are not legitimate model/runtime inputs for fair head-to-head comparisons.
   BAGEL now hides oracle metadata by default in `BaselineRunner`; controlled
   validation must opt in with `options.expose_oracle_metadata: true`.

## Interpretation of Baseline Failures

On the tainted GLM head-to-head run, non-BAGEL baselines failed for mixed reasons:

- Some failures were real method limitations: single-pass has no feedback loop;
  Reflexion and ReAct rely on natural-language feedback without structured
  falsification or safe-revision gates.
- Some failures were harness artifacts: absolute-path diff formatting was
  rejected before the latest patch normalization fix.
- Some failures were provider/run instability symptoms: the old concurrent
  cleanup bug and git lock failures make the whole pre-fix report unsuitable for
  statistical claims.

Therefore, the old numbers such as `claude_like 3/6`, `react 3/6`,
`openhands_like 2/6`, `reflexion 2/6`, and `single_pass 1/6` should be described
only as a pre-fix diagnostic observation, not as evidence of theoretical
superiority or inferiority.

## Valid Experimental Protocol Going Forward

1. Use mechanism-development suites in two modes only:
   - Controlled mechanism validation: BAGEL may set
     `options.expose_oracle_metadata: true` to validate internal phase closure.
   - Fair head-to-head: all agents, including BAGEL, must run with oracle metadata
     hidden. This is now the default.

2. Use representative external suites for paper headline claims:
   SWE-bench style tasks, diagnostic benchmark families, and validation/test
   splits should be reported separately from controlled mechanism-dev results.

3. Treat emulator baselines as architecture controls, not product claims:
   `claude_like` and `openhands_like` in BAGEL are same-model emulators of common
   interaction patterns. Comparisons against actual Claude Code, OpenCode, or
   OpenHands CLIs require separate adapters and must be reported under their
   product names only when those CLIs are actually invoked.

4. Require paired, same-task, same-model comparison:
   All agents in a table must use the same provider/model, same task seed, same
   budget limits, and same pass/fail evaluator. Incomplete, timed-out, quota-hit,
   or harness-error cells must be tagged and excluded or reported as censored.

5. Preserve reproducibility artifacts:
   Keep manifest, config, task JSON, final patch, metrics, event database if
   available, provider/model id, cost ledger, and runner logs for every reported
   result. Never report an aggregate without the underlying per-task records.

