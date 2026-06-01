#!/usr/bin/env python3
"""Run Phase A/B SWE-bench pilots with bounded logs and storage guards."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.swebench.scripts.storage_guard import check_storage_budget

PROVIDERS = {
    "deepseek-chat": {
        "model": "openai/deepseek-chat",
        "api_base": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "deepseek-reasoner": {
        "model": "deepseek/deepseek-reasoner",
        "api_base": "https://api.deepseek.com/v1",
        "api_key_env": "DEEPSEEK_API_KEY",
    },
    "glm": {
        "model": "openai/glm-5.1",
        "api_base": "https://open.bigmodel.cn/api/coding/paas/v4",
        "api_key_env": "GLM_API_KEY",
    },
    "minimax": {
        "model": "minimax/MiniMax-M2.7",
        "api_base": "https://api.minimaxi.com/v1",
        "api_key_env": "MINIMAX_API_KEY",
    },
}


def _ensure_docker_ready() -> None:
    try:
        proc = subprocess.run(
            ["docker", "info"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=8,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Docker health check timed out; refusing to start SWE-bench.") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip().splitlines()
        detail = err[0] if err else "unknown docker error"
        raise RuntimeError(f"Docker is not ready; refusing to start SWE-bench: {detail}")


class BoundedLog:
    def __init__(self, path: Path, max_mb: int) -> None:
        self.path = path
        self.max_bytes = max_mb * 1024 * 1024
        self.written = 0
        self.truncated = False
        self.handle = path.open("w", encoding="utf-8", errors="replace")

    def write(self, text: str) -> None:
        data = text.encode("utf-8", errors="replace")
        if self.written + len(data) <= self.max_bytes:
            self.handle.write(text)
            self.handle.flush()
            self.written += len(data)
            return
        if not self.truncated:
            self.handle.write(
                "\n[bagel] log cap reached; further output suppressed. "
                "Predictions/manifests remain authoritative.\n"
            )
            self.handle.flush()
            self.truncated = True

    def close(self) -> None:
        self.handle.close()


def _run(cmd: list[str], log_path: Path, max_log_mb: int) -> int:
    log = BoundedLog(log_path, max_log_mb)
    try:
        log.write("$ " + " ".join(cmd) + "\n")
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="")
            log.write(line)
        return proc.wait()
    finally:
        log.close()


def _phase_a_cmd(args: argparse.Namespace, provider: dict[str, str], output_dir: Path) -> list[str]:
    return [
        sys.executable,
        str(ROOT / "experiments" / "swebench" / "scripts" / "run_sweagent_official_baseline.py"),
        "--instances",
        args.instances,
        "--model",
        provider["model"],
        "--model-api-base",
        provider["api_base"],
        "--model-api-key-env",
        provider["api_key_env"],
        "--workers",
        str(args.workers),
        "--step-limit",
        str(args.step_limit),
        "--cost-limit",
        str(args.cost_limit),
        "--wall-time-limit-seconds",
        str(args.wall_time_limit_seconds),
        "--output",
        str(output_dir),
    ]


def _phase_b_cmd(args: argparse.Namespace, provider: dict[str, str], output_path: Path) -> list[str]:
    cmd = [
        sys.executable,
        str(ROOT / "experiments" / "swebench" / "scripts" / "run_sweagent_pipeline.py"),
        "--instances",
        args.instances,
        "--model",
        provider["model"],
        "--model-api-base",
        provider["api_base"],
        "--model-api-key-env",
        provider["api_key_env"],
        "--workers",
        str(args.workers),
        "--num-workers",
        str(args.harness_workers),
        "--step-limit",
        str(args.step_limit),
        "--cost-limit",
        str(args.cost_limit),
        "--wall-time-limit-seconds",
        str(args.wall_time_limit_seconds),
        "--output",
        str(output_path),
        "--append",
    ]
    if args.skip_harness:
        cmd.append("--skip-harness")
    return cmd


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase A/B SWE-bench benchmark")
    parser.add_argument("--provider", choices=sorted(PROVIDERS), required=True)
    parser.add_argument("--phase", choices=["a", "b", "all"], default="all")
    parser.add_argument(
        "--instances",
        default=str(ROOT / "benchmarks" / "swebench_verified" / "swebench_verified_10task.jsonl"),
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--harness-workers", type=int, default=4)
    parser.add_argument("--step-limit", type=int, default=250)
    parser.add_argument("--cost-limit", type=float, default=5.0)
    parser.add_argument("--wall-time-limit-seconds", type=int, default=0)
    parser.add_argument("--skip-harness", action="store_true")
    parser.add_argument("--skip-docker-check", action="store_true", help="Only for non-Docker dry-runs")
    parser.add_argument("--max-log-mb", type=int, default=int(os.environ.get("BAGEL_BENCH_MAX_LOG_MB", "50")))
    parser.add_argument("--output-root", default=str(ROOT / "runs" / "swebench_phase_ab"))
    args = parser.parse_args()

    provider = PROVIDERS[args.provider]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip().strip('"').strip("'")
    if not os.environ.get(provider["api_key_env"]):
        raise RuntimeError(f"Missing {provider['api_key_env']}")

    output_root = Path(args.output_root) / args.provider
    output_root.mkdir(parents=True, exist_ok=True)
    try:
        report = check_storage_budget(output_root, workers=args.workers)
    except RuntimeError as exc:
        raise SystemExit(f"[bagel] preflight failed: {exc}") from exc
    print(
        f"[bagel] storage ok: {report.free_gib:.1f} GiB free, "
        f"threshold {report.min_free_gib:.1f} GiB, output {report.output_gib:.2f} GiB"
    )
    if not args.skip_docker_check:
        try:
            _ensure_docker_ready()
        except RuntimeError as exc:
            raise SystemExit(f"[bagel] preflight failed: {exc}") from exc

    started = int(time.time())
    phases = ["a", "b"] if args.phase == "all" else [args.phase]
    for phase in phases:
        if phase == "a":
            phase_output = output_root / "phase_a_official"
            cmd = _phase_a_cmd(args, provider, phase_output)
        else:
            phase_output = output_root / "phase_b_bagel" / "predictions.jsonl"
            cmd = _phase_b_cmd(args, provider, phase_output)
        log_path = output_root / f"phase_{phase}_{started}.log"
        print(f"[bagel] running phase {phase.upper()} for {args.provider}; log={log_path}")
        code = _run(cmd, log_path, args.max_log_mb)
        if code != 0:
            raise SystemExit(code)


if __name__ == "__main__":
    main()
