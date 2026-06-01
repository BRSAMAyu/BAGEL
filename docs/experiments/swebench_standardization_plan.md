# SWE-bench Standardization Plan

Date: 2026-05-31

This is the binding plan for moving BAGEL from mechanism diagnostics to
paper-facing SWE-bench claims.

## Current Data Audit

### Mechanism results are useful but not sufficient

The current mechanism suites support an internal theory claim:

- DeepSeek ablation, 6 tasks x 10 variants:
  - `bagel_full`: 5/6.
  - `bagel_no_fig`: 0/6.
  - `bagel_no_probe`: 1/6.
  - `bagel_random_probe`: 2/6.
- GLM refined ablation, 6 tasks x 10 variants:
  - `bagel_full`: 6/6.
  - `bagel_no_probe`: 3/6.
  - `bagel_random_probe`: 1/6.
  - Several components are neutral on this simple suite.
- GLM diagnostic 21, 21 tasks x 10 variants:
  - `bagel_full`: 19/21.
  - `bagel_no_fig`: 4/21.
  - `bagel_no_precommit`: 2/21.
  - `bagel_no_probe`: 13/21.

Interpretation: FIG, precommit, and probe quality are real mechanism signals.
Safe revision, omitted-belief handling, heterogeneous audit, adversarial probes,
and linear evidence need harder tasks before we can claim external validity.

### Current SWE-bench results are not paper-facing

Existing SWE-bench pilot outputs are mostly 0%:

- `runs/swebench_verified_pilot_report.json`: 0/120.
- `runs/glm_swebench_verified_pilot_refined/combined_report.json`: 0/110.
- `runs/glm_swebench_verified_pilot_refined_v2/combined_report.json`: 0/50.
- `runs/minimax_swebench_v2/experiment_report.json`: 1/4, where the only
  pass is synthetic `synthetic__add-one-001`.

Interpretation: the local SWE-bench pipeline can execute patches, but our
current in-process BAGEL/runner scaffold is not yet a competitive SWE-bench
agent. Claude's report that the models repeatedly generated test-file patches
instead of source fixes is consistent with these results.

### Leakage and validity fixes

The previous in-process runner used `metadata.gold_patch` to derive target
files. This is answer leakage for standard SWE-bench. The runner now treats
gold patches as oracle metadata and refuses to infer target files from them
unless `metadata.allow_gold_patch_target_files` is explicitly set for a
controlled diagnostic.

Stop-ship rule: no result generated with gold-patch localization may be used as
a public SWE-bench claim.

## Standard Evaluation Ladder

### Phase A: Official mini-SWE-agent baseline

Goal: establish that our environment, model credentials, Docker images, and
SWE-bench harness work under the same scaffold widely used by the field.

Runner:

```bash
python experiments/swebench/scripts/run_sweagent_official_baseline.py \
  --instances benchmarks/swebench_verified/swebench_verified_pilot_suite.json \
  --model <litellm-model-name> \
  --output runs/swebench_official_mini_baseline
```

Acceptance:

- Produces `preds.json` and enriched `predictions.jsonl`.
- Every row has `instance_id`, `model_name_or_path`, and `model_patch`.
- Official `swebench.harness.run_evaluation` can evaluate those predictions.
- At least one real SWE-bench task resolves with a strong reference model
  before we draw conclusions about BAGEL.

### Phase B: BAGEL-on-mini-SWE-agent

Goal: test BAGEL's belief-attribution layer while keeping the standard
mini-SWE-agent environment/model/scaffold constant.

Runner:

```bash
python experiments/swebench/scripts/run_sweagent_pipeline.py \
  --instances benchmarks/swebench_verified/swebench_verified_pilot_suite.json \
  --model <same-litellm-model-name> \
  --output runs/swebench_bagel_mini/predictions.jsonl \
  --config swebench.yaml \
  --step-limit 250 \
  --cost-limit 5.0 \
  --workers 4 \
  --wall-time-limit-seconds 0 \
  --skip-harness
```

Then evaluate:

```bash
python -m swebench.harness.run_evaluation \
  --dataset_name princeton-nlp/SWE-bench_Verified \
  --predictions_path runs/swebench_bagel_mini/predictions.jsonl \
  --max_workers 2 \
  --run_id bagel_mini_pilot
```

Acceptance:

- Uses mini-SWE-agent `get_sb_environment()` and official Docker image naming.
- Uses mini-SWE-agent's official `swebench.yaml` task prompt/submission
  protocol by default, then only overrides model, environment class, and budget
  fields.
- Uses the mini-SWE-agent `submission` as `model_patch`.
- Records trajectory, manifest, exit status, cost, token/API call count, image
  name, BAGEL belief-extraction stats, belief activation rate, FIG node/edge
  counts, and failure logs for every instance.
- Supports `--append` resume and skips completed `instance_id`s unless
  `--redo-existing` is set.
- Supports `--workers 4` for parallel prediction generation. Prediction and
  sidecar writes remain serialized by the parent process.
- Does not depend on the model voluntarily emitting `belief_commit` YAML.
  Phase B uses a harness-mediated action-precommit contract: every parsed
  mini-SWE-agent action is converted into a conservative, schema-valid,
  falsifiable belief before execution. The claim is limited to the action's
  expected evidence/repair utility and must not fabricate a root-cause claim.
  Explicit YAML beliefs are accepted when valid; otherwise action-derived
  beliefs are recorded with `confidence_textual=harness_action_precommit`.
- Corrective feedback is runtime-mediated, not global prompt injection. After
  failing executable feedback, the arbiter/safe-revision result is converted
  into a targeted `[BAGEL CORRECTION]` turn containing target beliefs, affected
  actions, observed failure signal, safe-revision status, and rollback state.
  The next model action must avoid repeating stale repair paths unchanged.
- Unsafe revision attempts use controlled rollback when a pre-action workspace
  diff checkpoint is available. Sidecar records must report
  `correction_feedback_count`, `revision_decision_count`,
  `controlled_rollback_count`, and `controlled_rollback_failures`.
- Recovery validation gate is enabled by default. After a correction or
  rollback, final submission is blocked until a validation command passes.
  Sidecar records must report `validation_gate_block_count`,
  `recovery_validation_success_count`, and
  `recovery_validation_failure_count`.
- Stop-ship: any Phase B run with attempted actions but
  `belief_activation_rate == 0` is a scaffold failure, not a BAGEL result.
- Reports paired win/loss/tie against Phase A on exactly the same instances.

SWE-bench scaffold ablations:

```text
full
no_belief
no_arbiter
no_shadow
no_evidence
no_safe_revision
no_corrective_feedback
no_controlled_rollback
no_recovery_validation_gate
```

The last three isolate the v2.1 recovery loop from belief activation itself.

### Phase C: BAGEL CLI black-box benchmark

Goal: evaluate the actual product experience, not the mechanism-only scaffold.

Runner class:

```bash
python experiments/swebench/scripts/run_bagel_cli_phase_c.py \
  --instances benchmarks/swebench_verified/swebench_verified_pilot_suite.json \
  --config configs/minimax_executor.yaml \
  --output runs/swebench_bagel_cli_phase_c/predictions.jsonl \
  --skip-harness \
  --limit 4
```

This runner emits standard SWE-bench prediction JSONL plus sidecar task
records, failures, and manifest files. Product comparisons must remain separate
from same-scaffold mechanism comparisons.

Acceptance:

- Exact CLI command, version, timeout, permission mode, and final diff are
  recorded.
- The CLI is treated as a black-box product. No oracle metadata, no hidden
  target files, no prompt-only advantage over control CLIs.
- Failed CLI invocations still emit one standard prediction row with an empty
  `model_patch` and write the error details to sidecar files.

## Reporting Rules

Use three separate tables:

1. Same-scaffold model baseline: official mini-SWE-agent.
2. Mechanism delta: BAGEL-on-mini-SWE-agent vs official mini-SWE-agent on the
   same model, same instances, same budgets.
3. Product delta: BAGEL CLI vs external CLIs as black-box systems.

Do not merge these tables. They answer different questions.

## Immediate Next Runs

1. Run official mini-SWE-agent on the 3 real Django pilot tasks plus synthetic
   smoke only to verify environment behavior.
2. Repeat with one strong reference model. Weak-model failure is not enough to
   diagnose the scaffold.
3. Run BAGEL-on-mini-SWE-agent on the same instances and compare paired
   outcomes.
4. Only after Phase A and B pass, run BAGEL CLI as black-box against the same
   prediction/evaluation pipeline.
