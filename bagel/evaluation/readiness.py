from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bagel.benchmarks.diagnostic.generator import diagnostic_suite_summary, generate_diagnostic_suite
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.config.loader import load_config


@dataclass(frozen=True)
class ReadinessCheck:
    name: str
    passed: bool
    detail: str
    blocking: bool = True


@dataclass
class ReadinessReport:
    checks: list[ReadinessCheck] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(check.passed or not check.blocking for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "checks": [check.__dict__ for check in self.checks],
        }


def check_experiment_readiness(root: Path = Path("."), *, require_live_llm: bool = False) -> ReadinessReport:
    root = root.resolve()
    checks: list[ReadinessCheck] = []

    def add(name: str, passed: bool, detail: str, blocking: bool = True) -> None:
        checks.append(ReadinessCheck(name, passed, detail, blocking))

    required_files = [
        "configs/minimax_executor.yaml",
        "configs/glm_executor.yaml",
        "configs/deepseek_executor.yaml",
        "configs/live_multimodel_executor.yaml",
        "configs/benchmarks/diagnostic.yaml",
        "configs/mechanism_v21_smoke.yaml",
        "examples/mechanism_dev_v2_suite.json",
        "configs/pricing.yaml",
    ]
    for rel in required_files:
        add(f"file:{rel}", (root / rel).exists(), rel)

    try:
        cfg = load_config(root / "configs/minimax_executor.yaml")
        model = cfg.models.get("executor")
        add(
            "config:minimax_executor",
            bool(model and model.provider == "minimax" and model.enabled and model.api_key_env == "MINIMAX_API_KEY"),
            "executor provider=minimax enabled with MINIMAX_API_KEY",
        )
    except Exception as exc:
        add("config:minimax_executor", False, str(exc))

    for rel, name, expected_provider, expected_env in [
        ("configs/glm_executor.yaml", "glm_executor", "glm", "GLM_API_KEY"),
        ("configs/deepseek_executor.yaml", "deepseek_executor", "openai", "DEEPSEEK_API_KEY"),
    ]:
        try:
            cfg = load_config(root / rel)
            model = cfg.models.get("executor")
            add(
                f"config:{name}",
                bool(model and model.provider == expected_provider and model.enabled and model.api_key_env == expected_env),
                f"executor provider={expected_provider} enabled with {expected_env}",
            )
        except Exception as exc:
            add(f"config:{name}", False, str(exc))

    try:
        cfg = load_config(root / "configs/live_multimodel_executor.yaml")
        executor = cfg.models.get("executor")
        primary = cfg.models.get("primary_auditor")
        adversarial = cfg.models.get("adversarial_auditor")
        add(
            "config:live_multimodel_priority",
            bool(
                executor and executor.provider == "minimax" and executor.enabled
                and primary and primary.provider == "glm" and primary.enabled
                and adversarial and adversarial.provider == "openai" and adversarial.enabled
            ),
            "executor=minimax, primary_auditor=glm, adversarial_auditor=deepseek/openai",
        )
    except Exception as exc:
        add("config:live_multimodel_priority", False, str(exc))

    key_present = bool(os.environ.get("MINIMAX_API_KEY"))
    add(
        "env:minimax_api_key",
        key_present,
        "MINIMAX_API_KEY present" if key_present else "set MINIMAX_API_KEY for live MiniMax runs",
        blocking=require_live_llm,
    )
    glm_key_present = bool(os.environ.get("GLM_API_KEY") or os.environ.get("BIGMODEL_API_KEY"))
    add(
        "env:glm_api_key",
        glm_key_present,
        "GLM_API_KEY or BIGMODEL_API_KEY present" if glm_key_present else "set GLM_API_KEY for live GLM runs",
        blocking=require_live_llm,
    )
    deepseek_key_present = bool(os.environ.get("DEEPSEEK_API_KEY"))
    add(
        "env:deepseek_api_key",
        deepseek_key_present,
        "DEEPSEEK_API_KEY present" if deepseek_key_present else "set DEEPSEEK_API_KEY for live DeepSeek runs",
        blocking=require_live_llm,
    )

    try:
        summary = diagnostic_suite_summary()
        tasks = generate_diagnostic_suite()
        add("diagnostic:suite_count", len(tasks) == sum(summary.values()), f"{len(tasks)} generated / {sum(summary.values())} expected")
    except Exception as exc:
        add("diagnostic:suite_count", False, str(exc))

    for rel in ["configs/benchmarks/diagnostic.yaml", "configs/mechanism_v21_smoke.yaml"]:
        try:
            tasks, agents, output = load_benchmark_suite(root / rel)
            add(f"manifest:{rel}", bool(tasks and agents and output), f"tasks={len(tasks)} agents={len(agents)} output={output}")
        except Exception as exc:
            add(f"manifest:{rel}", False, str(exc))

    docker_cli = shutil.which("docker") is not None
    add("docker:cli", docker_cli, "docker command available" if docker_cli else "docker command missing", blocking=False)
    if docker_cli:
        try:
            result = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            add("docker:daemon", result.returncode == 0, result.stdout.strip() or result.stderr.strip(), blocking=False)
        except Exception as exc:
            add("docker:daemon", False, str(exc), blocking=False)

    return ReadinessReport(checks)
