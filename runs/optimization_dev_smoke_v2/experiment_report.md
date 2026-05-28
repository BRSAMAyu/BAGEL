# Experiment Report

## 1. Setup

- commit_hash: `27d51355bae88c36a71ceeefcd50f818d2d4e4b3`
- config_path: `configs/bagel_full.yaml`
- config_hash: `a5a1dddf3309440172d4de14666c6785fa03e65a636e921b5e5932f9b58bd72d`
- benchmark_path: `configs/mechanism_dev_smoke.yaml`
- benchmark_hash: `5c77143c1730ceb578586830a05bfa72f330abf492ecb7f3b7cdb6a43c195181`
- prompt_version_hash: `ada75833d4b3ae325f051da94ea20fdf51adbd6d70aff3b736074c8b63b34645`
- split: `dev`
- auto_optimize: `True`
- seed_policy: `deterministic local IDs where tests request it; benchmark bootstrap seed=17`

## 2. Main Results

| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |
| --- | --- | --- | ---: | ---: | ---: |
| bagel_full | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.55 |
| bagel_no_probe | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 3.14 |
| bagel_no_safe_revision | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 8.04 |
| best_of_n_verifier | 1.000 (1.000, 1.000) | 1.000 (1.000, 1.000) | 3.000 | 0.0 | 7.97 |
| reflexion | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.31 |
| single_pass | 1.000 (1.000, 1.000) | 0.000 (0.000, 0.000) | 3.000 | 0.0 | 2.25 |

## 3. Ablation Results

| variant | resolved | delta vs full | paired win/loss/tie |
| --- | ---: | ---: | --- |
| bagel_no_probe | 1.000 | +0.000 | 0/0/2 |
| bagel_no_safe_revision | 1.000 | +0.000 | 0/0/2 |
| best_of_n_verifier | 1.000 | +0.000 | 0/0/2 |
| reflexion | 1.000 | +0.000 | 0/0/2 |
| single_pass | 1.000 | +0.000 | 0/0/2 |

## 4. Failure Clusters

| cluster | count | representative tasks | suspected module |
| --- | ---: | --- | --- |
| none | 0 |  |  |

## 5. Probe Analysis

| agent | valid rate | noisy rate | entropy reduction |
| --- | ---: | ---: | ---: |
| bagel_full | 1.000 | 0.000 | 0.000 |
| bagel_no_probe | 0.000 | 0.000 | 1.000 |
| bagel_no_safe_revision | 1.000 | 0.000 | 0.000 |
| best_of_n_verifier | 1.000 | 0.000 | 0.000 |
| reflexion | 0.000 | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 | 0.000 |

## 6. Safe Revision Analysis

| agent | cascade failure | regression breakage |
| --- | ---: | ---: |
| bagel_full | 0.000 | 0.000 |
| bagel_no_probe | 0.000 | 0.000 |
| bagel_no_safe_revision | 0.000 | 0.000 |
| best_of_n_verifier | 0.000 | 0.000 |
| reflexion | 0.000 | 0.000 |
| single_pass | 0.000 | 0.000 |

## 7. Recommendations

- **Increase Dev benchmark discriminativity** (human-review, BenchmarkDesign): All agents and ablations reached 100% on the current Dev subset, so it cannot measure mechanism contribution.
  - Add tasks where single-pass zip repair is insufficient.
  - Add hidden regression-style tests for dtype/API/omitted-belief categories.
  - Keep these additions in Dev/Validation only until frozen; do not alter Test Set success criteria.
  - rollback: Reject benchmark changes that alter existing task success criteria or remove difficult tasks.

