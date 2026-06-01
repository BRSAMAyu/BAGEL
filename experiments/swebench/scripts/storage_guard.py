"""Storage safety checks for SWE-bench generation and harness runs."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

GIB = 1024**3


@dataclass(frozen=True)
class StorageReport:
    path: str
    free_gib: float
    min_free_gib: float
    output_gib: float
    max_output_gib: float


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number, got {raw!r}") from exc


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, dirs, files in os.walk(path):
        root_path = Path(root)
        for name in files:
            try:
                total += (root_path / name).stat().st_size
            except OSError:
                continue
        for name in list(dirs):
            if (root_path / name).is_symlink():
                dirs.remove(name)
    return total


def check_storage_budget(
    output_path: str | Path,
    *,
    workers: int = 1,
    min_free_gib: float | None = None,
    max_output_gib: float | None = None,
) -> StorageReport:
    """Fail fast before benchmark jobs can consume the remaining disk.

    Environment overrides:
    - BAGEL_BENCH_MIN_FREE_GIB: default 30 GiB, plus 2 GiB per extra worker.
    - BAGEL_BENCH_MAX_OUTPUT_GIB: default 8 GiB for one run directory.
    """
    output = Path(output_path)
    output_dir = output if output.suffix == "" else output.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    min_free = (
        min_free_gib
        if min_free_gib is not None
        else _env_float("BAGEL_BENCH_MIN_FREE_GIB", 30.0) + max(0, workers - 1) * 2.0
    )
    max_output = (
        max_output_gib
        if max_output_gib is not None
        else _env_float("BAGEL_BENCH_MAX_OUTPUT_GIB", 8.0)
    )

    usage = shutil.disk_usage(output_dir)
    free_gib = usage.free / GIB
    output_gib = _dir_size_bytes(output_dir) / GIB
    report = StorageReport(
        path=str(output_dir),
        free_gib=free_gib,
        min_free_gib=min_free,
        output_gib=output_gib,
        max_output_gib=max_output,
    )

    if free_gib < min_free:
        raise RuntimeError(
            "Insufficient free disk for SWE-bench run: "
            f"{free_gib:.1f} GiB available, need at least {min_free:.1f} GiB. "
            "Free Docker disk/images or lower BAGEL_BENCH_MIN_FREE_GIB only for small smoke runs."
        )
    if output_gib > max_output:
        raise RuntimeError(
            "Output directory exceeds benchmark budget: "
            f"{output_gib:.1f} GiB at {output_dir}, limit {max_output:.1f} GiB. "
            "Archive or remove old run outputs before resuming."
        )
    return report


def check_docker_ready() -> None:
    """Verify Docker daemon availability before creating SWE-bench sandboxes."""
    try:
        proc = subprocess.run(
            ["docker", "info"],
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
