from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def _extract_target_files_from_patch(patch: str) -> list[str]:
    """Parse unified diff headers to get the list of modified files."""
    if not patch:
        return []
    files = []
    for m in re.finditer(r"^diff --git a/(.+?) b/", patch, re.MULTILINE):
        files.append(m.group(1))
    return list(dict.fromkeys(files))  # deduplicate preserving order


def _parse_json_list(val) -> list[str]:
    """Parse a JSON string or list into a list of strings."""
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else [parsed]
        except (json.JSONDecodeError, TypeError):
            return [val] if val else []
    return []


def _derive_test_command(test_identifier: str) -> str:
    """Derive a valid pytest command from a SWE-bench test identifier.

    Handles:
      - Django: "test_foo (module.tests.Class)"
      - pytest: "path/to/test.py::TestClass::test_method"
    """
    # Django format: "test_foo (module.tests.Class)"
    m = re.match(r"test_\w+\s*\((\S+)\)", test_identifier)
    if m:
        test_module = m.group(1).rsplit(".", 1)[0]
        test_path = test_module.replace(".", "/") + ".py"
        return f"python -m pytest {test_path} -x"
    # pytest format: "path/to/test.py::TestClass::test_method"
    if "::" in test_identifier:
        parts = test_identifier.split("::")
        return f"python -m pytest {'::'.join(parts[:2])} -x"
    return ""


def load_swebench_live(
    source_path: Path,
    defaults: dict[str, Any],
    limit: int | None = None,
    *,
    split: str = "full",
    start_month: str | None = None,
    end_month: str | None = None,
    dataset: str | None = None,
) -> list[CodingTask]:
    tasks: list[CodingTask] = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not _passes_filters(row, start_month, end_month):
            continue
        tasks.append(_swebench_live_to_task(row, defaults))
        if limit and len(tasks) >= limit:
            break
    return tasks


def _passes_filters(row: dict[str, Any], start_month: str | None, end_month: str | None) -> bool:
    created = row.get("created_at") or row.get("pr_date") or ""
    if start_month and created < start_month:
        return False
    if end_month and created > end_month + "-31":
        return False
    return True


def _swebench_live_to_task(row: dict[str, Any], defaults: dict[str, Any]) -> CodingTask:
    instance_id = str(row.get("instance_id") or row.get("task_id", "swebench_live_unknown"))
    repo = row.get("repo") or ""
    repo_path = row.get("repo_path") or defaults.get("repo_path", ".")
    base_commit = row.get("base_commit") or defaults.get("base_commit")
    problem_statement = row.get("problem_statement") or row.get("description") or ""

    # Derive language from repo name or explicit field
    language = row.get("language") or _infer_language(repo)

    # Prefer real docker_image from dataset, fall back to generated one
    docker_image = row.get("docker_image") or _get_docker_image(instance_id, "linux")

    # Real test commands from dataset
    test_cmds = row.get("test_cmds") or []
    test_command = test_cmds[0] if test_cmds else defaults.get("test_command", "")

    rebuild_cmds = row.get("rebuild_cmds") or []

    # FAIL_TO_PASS / PASS_TO_PASS may be JSON strings or lists
    raw_ftp = row.get("FAIL_TO_PASS") or row.get("fail_to_pass") or []
    fail_to_pass = _parse_json_list(raw_ftp)
    raw_ptp = row.get("PASS_TO_PASS") or row.get("pass_to_pass") or []
    pass_to_pass = _parse_json_list(raw_ptp)
    test_patch = row.get("test_patch") or ""
    hints_text = row.get("hints_text") or row.get("all_hints_text") or ""
    log_parser = row.get("log_parser") or ""

    # If no explicit test_command, derive from FAIL_TO_PASS identifiers
    if not test_command and fail_to_pass:
        test_command = _derive_test_command(fail_to_pass[0])
    if not test_command:
        test_command = "python -m pytest -x"

    description = problem_statement
    if hints_text:
        description += f"\n\n## Hints\n{hints_text}"

    # Gold patches are evaluator-only data. Do not derive target files from
    # them unless a controlled oracle ablation explicitly opts in.
    target_files = defaults.get("target_files") or row.get("target_files") or []
    if not target_files and defaults.get("allow_gold_patch_target_files"):
        target_files = _extract_target_files_from_patch(row.get("patch") or "")

    return CodingTask(
        task_id=instance_id,
        name=instance_id,
        repo_path=Path(repo_path),
        test_command=str(test_command),
        description=str(description),
        target_files=target_files,
        base_commit=base_commit,
        metadata={
            **defaults.get("metadata", {}),
            "source": "swebench_live",
            "repo": repo,
            "raw": row,
            "fail_to_pass": fail_to_pass,
            "pass_to_pass": pass_to_pass,
            "test_patch": test_patch,
            "language": language,
            "test_cmds": test_cmds,
            "rebuild_cmds": rebuild_cmds,
            "log_parser": log_parser,
        },
        benchmark_source="swebench_live",
        evaluation_spec={
            "docker_image": docker_image,
            "platform": "linux",
            "prediction_format": "model_patch",
            "test_cmds": test_cmds,
            "rebuild_cmds": rebuild_cmds,
            "log_parser": log_parser,
        },
    )


def _infer_language(repo: str) -> str:
    if not repo:
        return "python"
    repo_lower = repo.lower()
    if "-js" in repo_lower or "/node" in repo_lower or "javascript" in repo_lower:
        return "javascript"
    if "-java" in repo_lower or "spring" in repo_lower:
        return "java"
    if "-go" in repo_lower or "go." in repo_lower:
        return "go"
    if "-rs" in repo_lower or "rust" in repo_lower:
        return "rust"
    if "-cpp" in repo_lower or "-c-" in repo_lower:
        return "cpp"
    return "python"


def _get_docker_image(instance_id: str, platform: str = "linux") -> str:
    med = "x86_64" if platform == "linux" else "win"
    name = instance_id.replace("__", "_1776_").lower()
    return f"starryzhang/sweb.eval.{med}.{name}"
