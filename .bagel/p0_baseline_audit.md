# P0 Baseline Audit Note

## Branch
`feat/benchmarks-v2` (HEAD: `6a06042`)

## Dirty State (Pre-P0)
- Modified tracked: `bagel/benchmarks/manifest.py`, `bagel/schemas/task.py` (benchmark work)
- Modified tracked: `bagel/cli/main.py`, `bagel/evaluation/runner.py` (benchmark adapters)
- Untracked: `bagel/adapters/`, `bagel/benchmarks/loaders/`, `configs/benchmarks/`
- Untracked: `docs/genesis_production_polish_p0_p7_final.md`

## Test Baseline
- Full suite: **446 passed** in **14.91s** (excluding `tests/benchmarks/` — pre-existing failures)
- Pre-existing failure: `test_devbench_loader` (unrelated benchmark schema change)

## Performance Baseline
- Full pytest wall time: 14.91s
- Mock ModelGateway latency: <1ms (in-memory mock)
- Token counting: now uses `TokenCounter` (char ratio fallback, tiktoken for OpenAI)
- Context budget: `TokenCounter.chars_to_tokens()` replaces `len // 4`

## Key Changes
1. `.gitignore`: simplified to blanket `runs/` ignore, added `*.bak`, `.sandbox_containment/`, `examples/swebench_repos/`, `ratty/`
2. `bagel/utils/token_counter.py`: new unified `TokenCounter` with layered fallback
3. `bagel/models/gateway.py`: replaced `len(prompt.split())` with `count_tokens()`
4. `bagel/aci/context_budget.py`: uses `TokenCounter` instead of hardcoded `CHARS_PER_TOKEN = 4`
5. `meta_budget_fraction`: reduced from 0.30 to 0.10 in `runtime_budget.py` and `config/loader.py`
6. `runs/`: removed 7159 tracked files from git index (files preserved on disk)

## Test Count Baseline: 446
- Every subsequent P phase must not decrease this count.
