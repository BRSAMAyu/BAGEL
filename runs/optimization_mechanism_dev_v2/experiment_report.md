# Experiment Report

## 1. Setup

- commit_hash: `27d51355bae88c36a71ceeefcd50f818d2d4e4b3`
- config_path: `configs/bagel_full.yaml`
- config_hash: `a5a1dddf3309440172d4de14666c6785fa03e65a636e921b5e5932f9b58bd72d`
- benchmark_path: `configs/mechanism_dev_v2.yaml`
- benchmark_hash: `d0e78358564b8534429a8dc0cde06a1ca527acedff1f181d3a1a813822e269c8`
- prompt_version_hash: `ada75833d4b3ae325f051da94ea20fdf51adbd6d70aff3b736074c8b63b34645`
- split: `dev`
- auto_optimize: `True`
- seed_policy: `deterministic local IDs where tests request it; benchmark bootstrap seed=17`

## 2. Main Results

| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |
| --- | --- | --- | ---: | ---: | ---: |
| bagel_full | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.70 |
| bagel_linear_evidence | 0.833 (0.667, 0.958) | 1.000 (1.000, 1.000) | 4.800 | 0.0 | 15.37 |
| bagel_no_counterfactual_priming | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.52 |
| bagel_no_fig | 0.833 (0.667, 0.958) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 2.77 |
| bagel_no_heterogeneous_audit | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.83 |
| bagel_no_omitted_belief | 0.667 (0.458, 0.833) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 29.79 |
| bagel_no_precommit | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.44 |
| bagel_no_probe | 0.500 (0.292, 0.708) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 3.39 |
| bagel_no_safe_revision | 0.833 (0.667, 0.958) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 17.58 |
| bagel_no_shadow_audit | 0.833 (0.667, 0.958) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 28.22 |
| bagel_random_probe | 0.667 (0.458, 0.833) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 3.01 |
| best_of_n_verifier | 0.000 (0.000, 0.000) | 0.000 (0.000, 0.000) | 0.000 | 0.0 | 2.69 |
| fixed_multi_agent | 0.000 (0.000, 0.000) | 0.000 (0.000, 0.000) | 0.000 | 0.0 | 3.52 |
| react | 0.000 (0.000, 0.000) | 0.000 (0.000, 0.000) | 0.000 | 0.0 | 14.13 |
| reflexion | 0.000 (0.000, 0.000) | 0.000 (0.000, 0.000) | 0.000 | 0.0 | 14.31 |
| single_pass | 0.000 (0.000, 0.000) | 0.000 (0.000, 0.000) | 0.000 | 0.0 | 2.01 |

## 3. Ablation Results

| variant | resolved | delta vs full | paired win/loss/tie |
| --- | ---: | ---: | --- |
| bagel_linear_evidence | 0.833 | -0.167 | 4/0/20 |
| bagel_no_counterfactual_priming | 1.000 | +0.000 | 0/0/24 |
| bagel_no_fig | 0.833 | -0.167 | 4/0/20 |
| bagel_no_heterogeneous_audit | 1.000 | +0.000 | 0/0/24 |
| bagel_no_omitted_belief | 0.667 | -0.333 | 8/0/16 |
| bagel_no_precommit | 1.000 | +0.000 | 0/0/24 |
| bagel_no_probe | 0.500 | -0.500 | 12/0/12 |
| bagel_no_safe_revision | 0.833 | -0.167 | 4/0/20 |
| bagel_no_shadow_audit | 0.833 | -0.167 | 4/0/20 |
| bagel_random_probe | 0.667 | -0.333 | 8/0/16 |
| best_of_n_verifier | 0.000 | -1.000 | 24/0/0 |
| fixed_multi_agent | 0.000 | -1.000 | 24/0/0 |
| react | 0.000 | -1.000 | 24/0/0 |
| reflexion | 0.000 | -1.000 | 24/0/0 |
| single_pass | 0.000 | -1.000 | 24/0/0 |

## 4. Failure Clusters

| cluster | count | representative tasks | suspected module |
| --- | ---: | --- | --- |
| executor_bad_belief | 128 | shape_broadcasting_001, shape_broadcasting_001, shape_broadcasting_001, shape_broadcasting_001, shape_broadcasting_001 | Executor |
| probe_invalid | 20 | shape_broadcasting_001, shape_broadcasting_001, shape_broadcasting_002, shape_broadcasting_002, shape_broadcasting_003 | ProbeEngine |
| missing_belief | 8 | api_contract_001, api_contract_002, api_contract_003, api_contract_004, omitted_belief_001 | ShadowGraphProjector |
| safe_revision_too_aggressive | 4 | hidden_regression_001, hidden_regression_002, hidden_regression_003, hidden_regression_004 | SafeRevisionManager |
| bad_evidence_matrix | 4 | evidence_dilution_001, evidence_dilution_002, evidence_dilution_003, evidence_dilution_004 | EvidenceMatrixBuilder |

## 5. Probe Analysis

| agent | valid rate | noisy rate | entropy reduction |
| --- | ---: | ---: | ---: |
| bagel_full | 1.000 | 0.000 | 0.117 |
| bagel_linear_evidence | 1.000 | 0.000 | 0.000 |
| bagel_no_counterfactual_priming | 1.000 | 0.000 | 0.117 |
| bagel_no_fig | 0.000 | 0.000 | 0.894 |
| bagel_no_heterogeneous_audit | 1.000 | 0.000 | 0.117 |
| bagel_no_omitted_belief | 1.000 | 0.000 | 0.061 |
| bagel_no_precommit | 1.000 | 0.000 | 0.117 |
| bagel_no_probe | 0.000 | 0.000 | 0.894 |
| bagel_no_safe_revision | 1.000 | 0.000 | 0.117 |
| bagel_no_shadow_audit | 1.000 | 0.000 | 0.190 |
| bagel_random_probe | 0.000 | 0.000 | 0.894 |
| best_of_n_verifier | 0.000 | 0.000 | 0.000 |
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

