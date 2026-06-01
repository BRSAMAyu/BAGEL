#!/usr/bin/env python3
"""Run SWE-bench scaffold ablation experiments.

For each model × ablation variant, runs Phase B (BAGEL on mini-SWE-agent) with
specific components disabled. Compares against Phase A baseline and Phase B full.

Ablation variants:
  full              — all components enabled (standard Phase B)
  no_belief         — disable belief extraction entirely (thin wrapper, = Phase A)
  no_arbiter        — beliefs tracked but arbiter decisions skipped
  no_shadow         — beliefs tracked but shadow graph projection skipped
  no_evidence       — beliefs tracked but evidence matrix skipped
  no_safe_revision  — arbiter runs but safe revision gate bypassed
  no_corrective_feedback — arbiter decisions are recorded but not fed back
  no_controlled_rollback — unsafe revisions do not restore pre-action diff
  no_recovery_validation_gate — corrected runs can submit without post-correction validation
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROVIDERS = {
    "deepseek-reasoner": {
        "model": "deepseek/deepseek-reasoner",
        "api_base": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "minimax": {
        "model": "minimax/MiniMax-M2.7",
        "api_base": "https://api.minimaxi.com/v1",
        "api_key_env": "MINIMAX_API_KEY",
    },
    "glm": {
        "model": "openai/glm-5.1",
        "api_base": "https://open.bigmodel.cn/api/coding/paas/v4",
        "api_key_env": "GLM_API_KEY",
    },
}

ABLATION_VARIANTS = {
    "full": {},
    "no_belief": {"enable_belief_extraction": False},
    "no_arbiter": {"enable_arbiter": False},
    "no_shadow": {"enable_shadow_projector": False},
    "no_evidence": {"enable_evidence_matrix": False},
    "no_safe_revision": {"enable_safe_revision": False},
    "no_corrective_feedback": {"enable_corrective_feedback": False},
    "no_controlled_rollback": {"enable_controlled_rollback": False},
    "no_recovery_validation_gate": {"enable_recovery_validation_gate": False},
}


def _load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ[key.strip()] = value.strip().strip('"').strip("'")


def _run_variant(
    provider: str,
    provider_cfg: dict,
    variant: str,
    ablation_kwargs: dict,
    instances: str,
    output_root: Path,
    workers: int,
    step_limit: int,
    cost_limit: float,
) -> int:
    output_dir = output_root / provider / f"phase_b_{variant}"
    output_dir.mkdir(parents=True, exist_ok=True)
    predictions_path = output_dir / "predictions.jsonl"

    # Build the ablation kwargs as agent config overrides
    # The run_sweagent_pipeline.py passes agent_config to BAGELAgent via recursive_merge.
    # We need to inject the ablation flags into the agent config.
    # Easiest path: set them as environment variables that the pipeline picks up.
    env_overrides = os.environ.copy()
    env_overrides["BAGEL_ABLATION_VARIANT"] = variant
    if ablation_kwargs:
        env_overrides["BAGEL_ABLATION_FLAGS"] = ",".join(
            f"{k}={str(v).lower()}" for k, v in ablation_kwargs.items()
        )
    else:
        env_overrides["BAGEL_ABLATION_FLAGS"] = ""

    cmd = [
        sys.executable,
        str(ROOT / "experiments" / "swebench" / "scripts" / "run_sweagent_pipeline.py"),
        "--instances", instances,
        "--model", provider_cfg["model"],
        "--model-api-base", provider_cfg["api_base"],
        "--model-api-key-env", provider_cfg["api_key_env"],
        "--workers", "1",
        "--num-workers", str(workers),
        "--step-limit", str(step_limit),
        "--cost-limit", str(cost_limit),
        "--output", str(predictions_path),
    ]

    log_path = output_dir / "run.log"
    print(f"[ablation] {provider}/{variant}: starting (log={log_path})")
    with open(log_path, "w", encoding="utf-8") as log_f:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            env=env_overrides,
            timeout=3600,
        )
    status = "OK" if proc.returncode == 0 else f"FAIL({proc.returncode})"
    print(f"[ablation] {provider}/{variant}: {status}")
    return proc.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description="SWE-bench scaffold ablation experiments")
    parser.add_argument("--providers", nargs="+", choices=sorted(PROVIDERS),
                        default=list(PROVIDERS))
    parser.add_argument("--variants", nargs="+", choices=list(ABLATION_VARIANTS),
                        default=list(ABLATION_VARIANTS))
    parser.add_argument("--instances", default=str(
        ROOT / "benchmarks" / "swebench_verified" / "swebench_verified_8task.jsonl"))
    parser.add_argument("--output-root", default=str(ROOT / "runs" / "swebench_ablation"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--step-limit", type=int, default=250)
    parser.add_argument("--cost-limit", type=float, default=5.0)
    args = parser.parse_args()

    _load_env()
    output_root = Path(args.output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    total = len(args.providers) * len(args.variants)
    done = 0
    failed = 0
    for provider_name in args.providers:
        provider_cfg = PROVIDERS[provider_name]
        if not os.environ.get(provider_cfg["api_key_env"]):
            print(f"Skipping {provider_name}: missing {provider_cfg['api_key_env']}")
            continue
        for variant_name in args.variants:
            ablation_kwargs = ABLATION_VARIANTS[variant_name]
            rc = _run_variant(
                provider_name, provider_cfg, variant_name, ablation_kwargs,
                args.instances, output_root, args.workers,
                args.step_limit, args.cost_limit,
            )
            done += 1
            if rc != 0:
                failed += 1
            print(f"[ablation] Progress: {done}/{total} ({failed} failed)")

    print(f"\n[ablation] Complete: {done}/{total} runs, {failed} failed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
