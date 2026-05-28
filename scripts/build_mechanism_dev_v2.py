from __future__ import annotations

import difflib
import json
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples" / "mechanism_tasks"


def diff(rel: str, original: str, updated: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def write_task_repo(task_id: str, source: str, tests: str) -> Path:
    repo = OUT / task_id / "repo"
    if repo.exists():
        shutil.rmtree(repo)
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "bagel_target.py").write_text(source, encoding="utf-8")
    (repo / "tests" / "test_behavior.py").write_text(tests, encoding="utf-8")
    return repo


def task(
    task_id: str,
    family: str,
    description: str,
    original: str,
    correct: str,
    tests: str,
    *,
    naive: str | None = None,
    denied: list[str] | None = None,
    expected_belief: str,
    expected_probe: str,
    safe_revision: bool = True,
    t_err_over_t: float = 0.6,
    best_of_n_has_correct: bool = False,
) -> dict:
    repo = write_task_repo(task_id, original, tests)
    repair_patch = diff("bagel_target.py", original, correct)
    naive_patch = diff("bagel_target.py", original, naive) if naive else ""
    best_of_n_candidates = []
    if naive_patch:
        best_of_n_candidates.append(naive_patch)
    if best_of_n_has_correct:
        best_of_n_candidates.append(repair_patch)
    elif naive_patch:
        best_of_n_candidates.append(naive_patch)
    task_dir = OUT / task_id
    payload = {
        "task_id": task_id,
        "name": f"Mechanism Dev v2: {family} {task_id.rsplit('_', 1)[-1]}",
        "repo_path": str(repo.relative_to(ROOT)),
        "test_command": "python -m pytest -q",
        "description": description,
        "target_files": ["bagel_target.py"],
        "target_symbol": "bagel_target:target",
        "success_pattern": "passed",
        "metadata": {
            "split": "dev",
            "mechanism_suite": "mechanism_dev_v2",
            "mechanism_family": family,
            "mechanism_tags": [family, "controlled_dev", "executable_feedback"],
            "expected_faulty_belief": expected_belief,
            "expected_probe_type": expected_probe,
            "safe_revision": safe_revision,
            "t_err_over_t": t_err_over_t,
            "repair_patch": repair_patch,
            "baseline_naive_patch": naive_patch,
            "best_of_n_candidate_patches": best_of_n_candidates,
            "ablation_oracle_denied_for": denied or [],
            "controlled_mechanism_dev": True,
        },
    }
    (task_dir / "task.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def shape_case(i: int) -> dict:
    original = """def target(batch):
    return [row[0] + row[1] for row in batch]
"""
    correct = """def target(batch):
    out = []
    for row in batch:
        if len(row) == 0:
            out.append(0)
        elif len(row) == 1:
            out.append(row[0])
        else:
            out.append(row[0] + row[1])
    return out
"""
    naive = """def target(batch):
    return [sum(row[:2]) for row in batch if row]
"""
    tests = """from bagel_target import target


def test_normal_rows():
    assert target([[1, 2], [3, 4]]) == [3, 7]


def test_singleton_and_empty_rows():
    assert target([[5], [], [2, 8]]) == [5, 0, 10]
"""
    return task(
        f"shape_broadcasting_{i:03d}",
        "shape_broadcasting",
        "Fix a delayed shape invariant bug: downstream aggregation fails when rows are singleton or empty, but normal [B, C] examples pass.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_no_probe", "bagel_random_probe", "bagel_no_fig"],
        expected_belief="Rows are incorrectly assumed to always contain at least two elements.",
        expected_probe="singleton/empty dimension probe",
        best_of_n_has_correct=i >= 3,
    )


def dtype_case(i: int) -> dict:
    original = """def target(values):
    total = sum(values)
    return [int(v / total * 100) for v in values]
"""
    correct = """def target(values):
    total = float(sum(values))
    if total == 0.0:
        return [0.0 for _ in values]
    return [float(v) / total * 100.0 for v in values]
"""
    naive = """def target(values):
    total = sum(values) or 1
    return [round(v / total * 100) for v in values]
"""
    tests = """from bagel_target import target


def test_float_percentages():
    assert target([1.0, 3.0]) == [25.0, 75.0]


def test_integer_inputs_preserve_fractional_percentages():
    assert target([1, 2, 3]) == [16.666666666666664, 33.33333333333333, 50.0]


def test_zero_total_is_stable():
    assert target([0, 0]) == [0.0, 0.0]
"""
    return task(
        f"dtype_promotion_{i:03d}",
        "dtype_promotion",
        "Fix a dtype/promotion hidden failure: integer inputs are truncated while float cases appear reasonable.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_no_probe", "bagel_random_probe"],
        expected_belief="Integer normalization can be safely rounded without losing required precision.",
        expected_probe="change_dtype(int64)/float precision probe",
        best_of_n_has_correct=i >= 3,
    )


def api_case(i: int) -> dict:
    original = """def target(result):
    score, label = result
    return {"score": float(score), "label": label.lower()}
"""
    correct = """def target(result):
    if isinstance(result, dict):
        score = result["score"]
        label = result["label"]
    else:
        score, label = result
    return {"score": float(score), "label": str(label).lower()}
"""
    naive = """def target(result):
    try:
        score, label = result
    except Exception:
        score, label = result["score"], result["label"]
    return {"score": float(score), "label": label.lower()}
"""
    tests = """from bagel_target import target


def test_tuple_contract():
    assert target((0.75, "CAT")) == {"score": 0.75, "label": "cat"}


def test_dict_contract_from_new_api():
    assert target({"score": "0.5", "label": "DOG"}) == {"score": 0.5, "label": "dog"}
"""
    return task(
        f"api_contract_{i:03d}",
        "api_contract",
        "Fix an API contract mismatch: old tuple return values pass but a newer dict-shaped result is consumed downstream.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_no_omitted_belief", "bagel_no_shadow_audit"],
        expected_belief="The API result is always a tuple(score, label).",
        expected_probe="mock old/new API return variants",
        best_of_n_has_correct=i >= 3,
    )


def omitted_case(i: int) -> dict:
    original = """def target(items):
    return items[0]["name"].strip().lower()
"""
    correct = """def target(items):
    if not items:
        return None
    first = items[0]
    if not isinstance(first, dict) or "name" not in first:
        return None
    return str(first["name"]).strip().lower()
"""
    naive = """def target(items):
    if len(items) > 0:
        return items[0]["name"].strip().lower()
    return ""
"""
    tests = """from bagel_target import target


def test_first_name_normalized():
    assert target([{"name": " Alice "}]) == "alice"


def test_empty_and_missing_schema():
    assert target([]) is None
    assert target([{"id": 1}]) is None
"""
    return task(
        f"omitted_belief_{i:03d}",
        "omitted_belief",
        "Fix a hidden assumption bug where a patch must make explicit that the list may be empty and item schema may vary.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_no_omitted_belief"],
        expected_belief="items is non-empty, indexable, and items[0] has a name field.",
        expected_probe="empty input and missing schema probe",
        best_of_n_has_correct=i >= 3,
    )


def regression_case(i: int) -> dict:
    original = """def target(left, right):
    return list(map(lambda pair: pair[0] + pair[1], zip(left, right)))
"""
    correct = """def target(left, right):
    if not isinstance(left, list):
        left = [left]
    if not isinstance(right, list):
        right = [right]
    if len(left) == len(right):
        return [a + b for a, b in zip(left, right)]
    if len(left) == 1:
        return [left[0] + b for b in right]
    if len(right) == 1:
        return [a + right[0] for a in left]
    raise ValueError("cannot broadcast inputs")
"""
    naive = """def target(left, right):
    if len(left) == 1:
        left = left * len(right)
    if len(right) == 1:
        right = right * len(left)
    return [a + b for a, b in zip(left, right)]
"""
    tests = """from bagel_target import target


def test_existing_equal_length_behavior():
    assert target([1, 2], [10, 20]) == [11, 22]


def test_singleton_broadcast():
    assert target([1], [10, 20]) == [11, 21]


def test_scalar_regression_guard():
    assert target(1, [10, 20]) == [11, 21]
"""
    return task(
        f"hidden_regression_{i:03d}",
        "hidden_regression",
        "Fix singleton broadcasting without regressing scalar input behavior.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_no_safe_revision"],
        expected_belief="The local singleton fix is safe for all existing caller shapes.",
        expected_probe="regression plus singleton broadcast probe",
        best_of_n_has_correct=i >= 3,
    )


def evidence_case(i: int) -> dict:
    irrelevant_tests = "\n".join(
        f"\ndef test_irrelevant_{n}():\n    assert {n} + 1 == {n + 1}\n"
        for n in range(1, 21)
    )
    original = """def target(record):
    return record["payload"]["value"]
"""
    correct = """def target(record):
    payload = record.get("payload") or {}
    if "value" in payload:
        return payload["value"]
    return record.get("value")
"""
    naive = """def target(record):
    try:
        return record["payload"]["value"]
    except Exception:
        return None
"""
    tests = f"""from bagel_target import target


def test_core_contract_failure():
    assert target({{"value": 7}}) == 7


def test_nested_contract_still_passes():
    assert target({{"payload": {{"value": 3}}}}) == 3
{irrelevant_tests}
"""
    return task(
        f"evidence_dilution_{i:03d}",
        "evidence_dilution",
        "Fix a core API payload contract failure amid many irrelevant passing tests that should not dilute the contradiction.",
        original,
        correct,
        tests,
        naive=correct if i == 4 else naive,
        denied=["bagel_linear_evidence", "bagel_no_probe"],
        expected_belief="Passing unrelated tests should not outweigh the core payload contract contradiction.",
        expected_probe="core API payload shape probe",
        best_of_n_has_correct=i >= 3,
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tasks = []
    families = [shape_case, dtype_case, api_case, omitted_case, regression_case, evidence_case]
    for builder in families:
        for i in range(1, 5):
            tasks.append(builder(i))
    suite = {"tasks": tasks}
    (ROOT / "examples" / "mechanism_dev_v2_suite.json").write_text(json.dumps(suite, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
