# Phase A/B SWE-bench Recovery Status

Date: 2026-05-31

## Current Blocker

Phase A/B real SWE-bench execution is blocked by Docker Desktop state, not by
BAGEL theory or mini-SWE-agent prompt logic.

Observed facts:

- Host free space is low for four-way SWE-bench runs: about 29 GiB free on
  `/System/Volumes/Data`.
- Docker daemon is not reachable:
  `unix:///Users/a/.docker/run/docker.sock` is missing.
- Docker Desktop VM disk exists at:
  `/Users/a/Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw`
- `Docker.raw` is configured up to 128 GiB and currently consumes about 45 GiB.
- Docker logs show the VM filesystem hit `no space left on device`, followed by
  ext4 journal abort and containerd metadata I/O errors.

Representative Docker log symptoms:

- `write .../Data/log/vm/init.log: no space left on device`
- `EXT4-fs ... Detected aborted journal`
- `write /var/lib/desktop-containerd/.../meta.db: input/output error`

Conclusion: further SWE-bench runs are unsafe until Docker is repaired or reset.
Running Phase A/B now would produce invalid results and can continue corrupting
Docker's containerd state.

## Engineering Fixes Landed

The benchmark pipeline now has hard safeguards:

- `scripts/run_phase_ab_swebench.py`
  - unified Phase A/B launcher for DeepSeek and GLM
  - four-way generation by default via `--workers 4`
  - bounded logs via `BAGEL_BENCH_MAX_LOG_MB` (default: 50 MiB)
  - full mini-SWE trajectories disabled by default
  - explicit Docker health check before any task starts
- `experiments/swebench/scripts/storage_guard.py`
  - fails fast when free disk is below benchmark threshold
  - default threshold: `30 + 2 * (workers - 1)` GiB
  - per-run output budget: `BAGEL_BENCH_MAX_OUTPUT_GIB` (default: 8 GiB)
- Phase B and official Phase A runners now support:
  - `--model-api-base`
  - `--model-api-key-env`
  - `--cost-tracking ignore_errors`
  - `--save-trajectories` as an opt-in only
  - `--skip-docker-check` only for dry-run tests
- SWE-bench-Live now uses the mini-SWE official Docker/prompt/submission path.
- SWE-bench-Live loader no longer derives `target_files` from gold patches unless
  an explicit oracle ablation opts in.

## Verified

Commands passed:

```bash
python -m pytest tests/test_swebench_runner_contract.py \
  tests/test_bagel_sweagent_belief_contract.py \
  tests/benchmarks/test_loaders.py -q

python -m py_compile scripts/run_phase_ab_swebench.py \
  experiments/swebench/scripts/run_sweagent_pipeline.py \
  experiments/swebench/scripts/run_sweagent_official_baseline.py \
  experiments/swebench/scripts/storage_guard.py \
  scripts/run_swebench_live.py
```

Preflight behavior:

```bash
python scripts/run_phase_ab_swebench.py --provider deepseek --phase a --skip-harness
# refuses to start when free disk is below the four-worker threshold

BAGEL_BENCH_MIN_FREE_GIB=1 python scripts/run_phase_ab_swebench.py \
  --provider deepseek --phase a --skip-harness
# passes storage but refuses to start because Docker is not reachable
```

## Required Recovery Before Real Runs

The next operator action must repair Docker Desktop. Safe options, in order:

1. Free substantial host disk outside this repository, then restart Docker
   Desktop and run `docker system prune` if the daemon comes back.
2. If Docker still cannot start, reset Docker Desktop to factory defaults. This
   deletes local Docker images, containers, volumes, and builder cache, but does
   not delete the BAGEL repository.
3. After Docker is healthy and host free space is above the guard threshold, run:

```bash
python scripts/run_phase_ab_swebench.py --provider deepseek --phase all --workers 4 --skip-harness
python scripts/run_phase_ab_swebench.py --provider glm --phase all --workers 4 --skip-harness
```

Then remove `--skip-harness` for official harness scoring once generation is
stable.
