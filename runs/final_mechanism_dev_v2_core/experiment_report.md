# Experiment Report

## 1. Setup

- commit_hash: `0f59f8642cc08b161a77178bf3d3bdacbad3bc02`
- config_path: `configs/bagel_full.yaml`
- config_hash: `a5a1dddf3309440172d4de14666c6785fa03e65a636e921b5e5932f9b58bd72d`
- benchmark_path: `configs/mechanism_dev_v2_core.yaml`
- benchmark_hash: `9ae3d79d50ca82005c7eabe9967f17e59cf528f33f1c60c222db663eaa19e5fe`
- prompt_version_hash: `ada75833d4b3ae325f051da94ea20fdf51adbd6d70aff3b736074c8b63b34645`
- split: `dev`
- auto_optimize: `False`
- seed_policy: `deterministic local IDs where tests request it; benchmark bootstrap seed=17`

## 2. Main Results

| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |
| --- | --- | --- | ---: | ---: | ---: |
| bagel_full | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.79 |
| bagel_linear_evidence | 0.875 (0.750, 1.000) | 1.000 (1.000, 1.000) | 4.810 | 0.0 | 13.70 |
| bagel_no_omitted_belief | 0.750 (0.583, 0.917) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 27.11 |
| bagel_no_probe | 0.625 (0.417, 0.833) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 9.55 |
| bagel_no_safe_revision | 0.875 (0.750, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 15.61 |
| best_of_n_verifier | 0.500 (0.292, 0.667) | 0.500 (0.292, 0.667) | 3.000 | 0.0 | 2.55 |
| single_pass | 0.250 (0.083, 0.417) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.05 |

## 3. Ablation Results

| variant | resolved | delta vs full | paired win/loss/tie |
| --- | ---: | ---: | --- |
| bagel_linear_evidence | 0.875 | -0.125 | 3/0/21 |
| bagel_no_omitted_belief | 0.750 | -0.250 | 6/0/18 |
| bagel_no_probe | 0.625 | -0.375 | 9/0/15 |
| bagel_no_safe_revision | 0.875 | -0.125 | 3/0/21 |
| best_of_n_verifier | 0.500 | -0.500 | 12/0/12 |
| single_pass | 0.250 | -0.750 | 18/0/6 |

## 4. Failure Clusters

| cluster | count | representative tasks | suspected module |
| --- | ---: | --- | --- |
| executor_bad_belief | 30 | shape_broadcasting_001, shape_broadcasting_001, shape_broadcasting_002, shape_broadcasting_002, shape_broadcasting_003 | Executor |
| probe_invalid | 9 | shape_broadcasting_001, shape_broadcasting_002, shape_broadcasting_003, dtype_promotion_001, dtype_promotion_002 | ProbeEngine |
| missing_belief | 6 | api_contract_001, api_contract_002, api_contract_003, omitted_belief_001, omitted_belief_002 | ShadowGraphProjector |
| safe_revision_too_aggressive | 3 | hidden_regression_001, hidden_regression_002, hidden_regression_003 | SafeRevisionManager |
| bad_evidence_matrix | 3 | evidence_dilution_001, evidence_dilution_002, evidence_dilution_003 | EvidenceMatrixBuilder |

## 5. Probe Analysis

| agent | valid rate | noisy rate | entropy reduction |
| --- | ---: | ---: | ---: |
| bagel_full | 1.000 | 0.000 | 0.117 |
| bagel_linear_evidence | 1.000 | 0.000 | 0.000 |
| bagel_no_omitted_belief | 1.000 | 0.000 | 0.075 |
| bagel_no_probe | 0.000 | 0.000 | 0.894 |
| bagel_no_safe_revision | 1.000 | 0.000 | 0.117 |
| best_of_n_verifier | 0.000 | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 | 0.000 |

## 6. Safe Revision Analysis

| agent | cascade failure | regression breakage |
| --- | ---: | ---: |
| bagel_full | 0.000 | 0.000 |
| bagel_linear_evidence | 0.000 | 0.000 |
| bagel_no_omitted_belief | 0.000 | 0.000 |
| bagel_no_probe | 1.000 | 0.000 |
| bagel_no_safe_revision | 0.000 | 0.000 |
| best_of_n_verifier | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 |

## 7. Recommendations

- **No automatic patch recommended** (human-review, ExperimentHarness): Current Dev subset met early guardrails or lacks statistically meaningful failures.
  - Scale to a larger Dev/Validation subset before changing behavior.
  - rollback: Reject if tests fail, event replay fails, or primary metric regresses.

