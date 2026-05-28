# Experiment Report

## 1. Setup

- commit_hash: `27d51355bae88c36a71ceeefcd50f818d2d4e4b3`
- config_path: `configs/bagel_full.yaml`
- config_hash: `a5a1dddf3309440172d4de14666c6785fa03e65a636e921b5e5932f9b58bd72d`
- benchmark_path: `configs/mechanism_dev.yaml`
- benchmark_hash: `c55aff6c7e760c117cd67eea1792311f1248f72731b5df196ced3c8f4af05ee0`
- prompt_version_hash: `ada75833d4b3ae325f051da94ea20fdf51adbd6d70aff3b736074c8b63b34645`
- split: `dev`
- auto_optimize: `True`
- seed_policy: `deterministic local IDs where tests request it; benchmark bootstrap seed=17`

## 2. Main Results

| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |
| --- | --- | --- | ---: | ---: | ---: |
| bagel_full | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.26 |
| bagel_linear_evidence | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 5.000 | 0.0 | 8.42 |
| bagel_no_counterfactual_priming | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 6.86 |
| bagel_no_fig | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 2.81 |
| bagel_no_heterogeneous_audit | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.25 |
| bagel_no_omitted_belief | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.07 |
| bagel_no_precommit | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.36 |
| bagel_no_probe | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 2.82 |
| bagel_no_safe_revision | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.10 |
| bagel_no_shadow_audit | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 6.96 |
| bagel_random_probe | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 2.92 |
| best_of_n_verifier | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.18 |
| fixed_multi_agent | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 4.000 | 0.0 | 2.10 |
| react | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.18 |
| reflexion | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.15 |
| single_pass | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.08 |

## 3. Ablation Results

| variant | resolved | delta vs full | paired win/loss/tie |
| --- | ---: | ---: | --- |
| bagel_linear_evidence | 1.000 | +0.000 | 0/0/4 |
| bagel_no_counterfactual_priming | 1.000 | +0.000 | 0/0/4 |
| bagel_no_fig | 1.000 | +0.000 | 0/0/4 |
| bagel_no_heterogeneous_audit | 1.000 | +0.000 | 0/0/4 |
| bagel_no_omitted_belief | 1.000 | +0.000 | 0/0/4 |
| bagel_no_precommit | 1.000 | +0.000 | 0/0/4 |
| bagel_no_probe | 1.000 | +0.000 | 0/0/4 |
| bagel_no_safe_revision | 1.000 | +0.000 | 0/0/4 |
| bagel_no_shadow_audit | 1.000 | +0.000 | 0/0/4 |
| bagel_random_probe | 1.000 | +0.000 | 0/0/4 |
| best_of_n_verifier | 1.000 | +0.000 | 0/0/4 |
| fixed_multi_agent | 1.000 | +0.000 | 0/0/4 |
| react | 1.000 | +0.000 | 0/0/4 |
| reflexion | 1.000 | +0.000 | 0/0/4 |
| single_pass | 1.000 | +0.000 | 0/0/4 |

## 4. Failure Clusters

| cluster | count | representative tasks | suspected module |
| --- | ---: | --- | --- |
| none | 0 |  |  |

## 5. Probe Analysis

| agent | valid rate | noisy rate | entropy reduction |
| --- | ---: | ---: | ---: |
| bagel_full | 1.000 | 0.000 | 0.000 |
| bagel_linear_evidence | 1.000 | 0.000 | 0.000 |
| bagel_no_counterfactual_priming | 1.000 | 0.000 | 0.000 |
| bagel_no_fig | 0.000 | 0.000 | 1.000 |
| bagel_no_heterogeneous_audit | 1.000 | 0.000 | 0.000 |
| bagel_no_omitted_belief | 1.000 | 0.000 | 0.000 |
| bagel_no_precommit | 1.000 | 0.000 | 0.000 |
| bagel_no_probe | 0.000 | 0.000 | 1.000 |
| bagel_no_safe_revision | 1.000 | 0.000 | 0.000 |
| bagel_no_shadow_audit | 1.000 | 0.000 | 0.000 |
| bagel_random_probe | 0.000 | 0.000 | 1.000 |
| best_of_n_verifier | 1.000 | 0.000 | 0.000 |
| fixed_multi_agent | 0.000 | 0.000 | 0.000 |
| react | 0.000 | 0.000 | 0.000 |
| reflexion | 0.000 | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 | 0.000 |

## 6. Safe Revision Analysis

| agent | cascade failure | regression breakage |
| --- | ---: | ---: |
| bagel_full | 0.000 | 0.000 |
| bagel_linear_evidence | 0.000 | 0.000 |
| bagel_no_counterfactual_priming | 0.000 | 0.000 |
| bagel_no_fig | 0.000 | 0.000 |
| bagel_no_heterogeneous_audit | 0.000 | 0.000 |
| bagel_no_omitted_belief | 0.000 | 0.000 |
| bagel_no_precommit | 0.000 | 0.000 |
| bagel_no_probe | 0.000 | 0.000 |
| bagel_no_safe_revision | 0.000 | 0.000 |
| bagel_no_shadow_audit | 0.000 | 0.000 |
| bagel_random_probe | 0.000 | 0.000 |
| best_of_n_verifier | 0.000 | 0.000 |
| fixed_multi_agent | 0.000 | 0.000 |
| react | 0.000 | 0.000 |
| reflexion | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 |

## 7. Recommendations

- **No automatic patch recommended** (human-review, ExperimentHarness): Current Dev subset met early guardrails or lacks statistically meaningful failures.
  - Scale to a larger Dev/Validation subset before changing behavior.
  - rollback: Reject if tests fail, event replay fails, or primary metric regresses.

