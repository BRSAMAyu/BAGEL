# Phase 2: Real LLM Mechanism Experiments — Execution Plan

## Objective
Run the core ablation study with real MiniMax-M2.7 API calls to produce the paper's central experimental results.

## Design
- **Tasks**: 24 synthetic mechanism_dev_v2 tasks (6 families × 4 tasks)
- **Agents**: 7 variants (1 full + 1 baseline + 5 ablations)
- **Total runs**: 168 (24 × 7)
- **Model**: MiniMax-M2.7 ($0.10/M tokens)
- **Estimated cost**: ~$4-8

## Agent Matrix
| Agent | Kind | Iterations | Tests |
|-------|------|-----------|-------|
| bagel_full | bagel_full | 3 | Full system |
| single_pass | single_pass | 1 | No iteration |
| best_of_n_verifier | best_of_n_verifier | 3, n=2 | Best-of-2 with verifier |
| bagel_no_probe | bagel_no_probe | 3 | No probe engine |
| bagel_no_omitted_belief | bagel_no_omitted_belief | 3 | No omitted belief detection |
| bagel_no_safe_revision | bagel_no_safe_revision | 3 | No safe revision |
| bagel_linear_evidence | bagel_linear_evidence | 3 | Linear evidence aggregation |

## Metrics Collected
- Primary: resolution rate (success/total)
- Secondary: first_pass_success_rate, recovery_after_first_failure
- Efficiency: token_cost, model_cost_usd, wall_clock_time, tool_call_count
- Mechanism-specific: valid_probe_rate, noisy_probe_rate, entropy_reduction, omitted_belief_precision/recall
- Safety: cascade_failure_rate, regression_breakage_rate

## Statistical Analysis
- Bootstrap 95% CI for each agent's resolution rate
- Cohen's d effect size for each ablation vs bagel_full
- McNemar paired test for each ablation vs bagel_full
- Paired win/loss/tie counts
- Bonferroni correction for 6 comparisons (α = 0.05/6 ≈ 0.0083)

## Expected Outcomes
Based on deterministic executor results:
- bagel_full should achieve highest resolution rate
- bagel_no_probe should show largest ablation effect (probe engine most impactful)
- single_pass should have lowest resolution rate
- Key question: do these effects replicate with real LLM?

## Output
- `runs/phase2_minimax_mechanism_dev_v2_core/experiment_report.json`
- `runs/phase2_minimax_mechanism_dev_v2_core/metrics_table.md`
- `runs/phase2_minimax_mechanism_dev_v2_core/aggregate_metrics.md`
