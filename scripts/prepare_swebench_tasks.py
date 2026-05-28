#!/usr/bin/env python3
"""Create SWE-bench pilot tasks: standalone single-file tasks derived from real repos.

Each task's buggy code MUST fail the test. Each fix MUST make the test pass.
"""
import difflib
import json
import subprocess
import tempfile
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS_DIR = ROOT / "examples" / "swebench_tasks"


def make_patch(buggy_code: str, fixed_code: str, filename: str = "bagel_target.py") -> str:
    """Generate a unified diff patch from buggy to fixed code."""
    buggy_lines = buggy_code.splitlines(keepends=True)
    fixed_lines = fixed_code.splitlines(keepends=True)
    diff = difflib.unified_diff(buggy_lines, fixed_lines, fromfile=f"a/{filename}", tofile=f"b/{filename}")
    return "".join(diff)


def make_task(task_id, name, buggy_code, fixed_code, test_code, description, target_file,
              family, faulty_belief, naive_patch=""):
    repair_patch = make_patch(buggy_code, fixed_code, target_file)
    task_dir = TASKS_DIR / task_id / "repo"
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / target_file).write_text(buggy_code)
    tests_dir = task_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "__init__.py").write_text("")
    (tests_dir / "test_behavior.py").write_text(test_code)

    return {
        "task_id": task_id,
        "name": name,
        "repo_path": f"examples/swebench_tasks/{task_id}/repo",
        "test_command": "python -m pytest -q",
        "description": description,
        "target_files": [target_file],
        "target_symbol": f"{target_file.replace('.py', '')}:target",
        "success_pattern": "passed",
        "metadata": {
            "split": "swebench_pilot",
            "source": "swebench_inspired",
            "mechanism_family": family,
            "expected_faulty_belief": faulty_belief,
            "safe_revision": True,
            "repair_patch": repair_patch,
            "baseline_naive_patch": naive_patch or repair_patch,
        },
    }


def verify_task(task):
    """Verify buggy code fails test, and fix makes test pass."""
    repo_path = Path(task['repo_path'])
    td = tempfile.mkdtemp()
    shutil.copytree(repo_path, td, dirs_exist_ok=True)
    r1 = subprocess.run(['python', '-m', 'pytest', '-q'], cwd=td, capture_output=True, text=True, timeout=30)
    buggy_fail = r1.returncode != 0
    # Apply patch via git (requires a git repo)
    patch_text = task['metadata']['repair_patch']
    subprocess.run(['git', 'init'], cwd=td, capture_output=True)
    subprocess.run(['git', 'add', '-A'], cwd=td, capture_output=True)
    subprocess.run(['git', 'commit', '-m', 'init', '--quiet'], cwd=td, capture_output=True)
    patch_path = Path(td) / 'fix.patch'
    patch_path.write_text(patch_text)
    apply_result = subprocess.run(['git', 'apply', str(patch_path)], cwd=td, capture_output=True, text=True)
    r2 = subprocess.run(['python', '-m', 'pytest', '-q'], cwd=td, capture_output=True, text=True, timeout=30)
    fixed_pass = r2.returncode == 0
    shutil.rmtree(td, ignore_errors=True)
    ok = buggy_fail and fixed_pass
    status = "OK" if ok else "FAIL"
    detail = ""
    if not buggy_fail:
        detail += f" [buggy passed: {r1.stdout.strip()[-80:]}]"
    if not fixed_pass:
        detail += f" [fix failed: {r2.stderr.strip()[-120:]}]"
        if apply_result.returncode != 0:
            detail += f" [patch error: {apply_result.stderr.strip()[-120:]}]"
    print(f"  {task['task_id']}: {status}{detail}")
    return ok


TASKS = []

# ── 1. Django: QuerySet distinct ordering bug ────────────────────────
TASKS.append(make_task(
    task_id="django_distinct_001",
    name="SWE-bench: Django distinct count bug",
    buggy_code="""\
def target(items, key=None):
    \"\"\"Return count of distinct items, optionally using a key function.\"\"\"
    seen = []
    for item in items:
        k = key(item) if key else item
        if k not in seen:
            seen.append(k)
    return len(seen)
""",
    fixed_code="""\
def target(items, key=None):
    \"\"\"Return count of distinct items, optionally using a key function.\"\"\"
    seen = set()
    for item in items:
        k = key(item) if key else item
        if k not in seen:
            seen.add(k)
    return len(seen)
""",
    test_code="""\
from bagel_target import target

def test_simple_distinct():
    assert target([1, 2, 2, 3, 3, 3]) == 3

def test_with_key():
    assert target(["Hello", "hello", "World"], key=str.lower) == 2

def test_empty():
    assert target([]) == 0

def test_large_list_performance():
    \"\"\"O(n^2) 'in list' check is too slow for large inputs.\"\"\"
    import time
    items = list(range(50000))
    start = time.time()
    result = target(items)
    elapsed = time.time() - start
    assert result == 50000
    assert elapsed < 1.0, f"Took {elapsed:.2f}s, should use set not list"
""",
    description="Fix distinct count: use set instead of list for O(1) lookups.",
    target_file="bagel_target.py",
    family="django",
    faulty_belief="List membership check is efficient enough for any input size.",
))

# ── 2. Flask: route matching with trailing slash ─────────────────────
TASKS.append(make_task(
    task_id="flask_route_001",
    name="SWE-bench: Flask route trailing slash normalization",
    buggy_code="""\
def target(routes, path):
    \"\"\"Match a request path against registered routes.\"\"\"
    for route in routes:
        if path == route:
            return route
    return None
""",
    fixed_code="""\
def target(routes, path):
    \"\"\"Match a request path against registered routes.\"\"\"
    for route in routes:
        normalized = path.rstrip('/') or '/'
        if normalized == (route.rstrip('/') or '/'):
            return route
    return None
""",
    test_code="""\
from bagel_target import target

def test_exact_match():
    routes = ["/home", "/about", "/contact"]
    assert target(routes, "/home") == "/home"

def test_trailing_slash():
    routes = ["/home/", "/about", "/contact"]
    result = target(routes, "/home")
    assert result == "/home/", f"Expected /home/ but got {result}"

def test_no_trailing_slash():
    routes = ["/home", "/about", "/contact"]
    result = target(routes, "/home/")
    assert result == "/home", f"Expected /home but got {result}"

def test_no_match():
    routes = ["/home", "/about"]
    assert target(routes, "/missing") is None
""",
    description="Fix route matching: trailing slashes should be normalized for matching.",
    target_file="bagel_target.py",
    family="flask",
    faulty_belief="Route paths are always exact string matches.",
))

# ── 3. Requests: cookie setdefault ──────────────────────────────────
TASKS.append(make_task(
    task_id="requests_cookie_001",
    name="SWE-bench: Requests cookie setdefault",
    buggy_code="""\
class CookieJar:
    def __init__(self):
        self._cookies = {}

    def set(self, name, value):
        self._cookies[name] = value

    def get(self, name, default=None):
        return self._cookies.get(name, default)

    def setdefault(self, name, default=None):
        if name not in self._cookies:
            self._cookies[name] = default
        return default
""",
    fixed_code="""\
class CookieJar:
    def __init__(self):
        self._cookies = {}

    def set(self, name, value):
        self._cookies[name] = value

    def get(self, name, default=None):
        return self._cookies.get(name, default)

    def setdefault(self, name, default=None):
        if name not in self._cookies:
            self._cookies[name] = default
        return self._cookies[name]
""",
    test_code="""\
from bagel_target import CookieJar

def test_set_and_get():
    jar = CookieJar()
    jar.set("session", "abc")
    assert jar.get("session") == "abc"

def test_setdefault_new_key():
    jar = CookieJar()
    result = jar.setdefault("theme", "dark")
    assert result == "dark"
    assert jar.get("theme") == "dark"

def test_setdefault_existing_key():
    jar = CookieJar()
    jar.set("theme", "light")
    result = jar.setdefault("theme", "dark")
    assert result == "light", f"Expected 'light' but got '{result}'"
    assert jar.get("theme") == "light"
""",
    description="Fix CookieJar.setdefault: should return existing value, not the default.",
    target_file="bagel_target.py",
    family="requests",
    faulty_belief="setdefault should always return the default value.",
))

# ── 4. SymPy: numeric simplification with complex ───────────────────
TASKS.append(make_task(
    task_id="sympy_numeric_001",
    name="SWE-bench: SymPy is_zero check",
    buggy_code="""\
def target(values):
    \"\"\"Return indices of values that are effectively zero (within tolerance).\"\"\"
    result = []
    for i, v in enumerate(values):
        if v == 0:
            result.append(i)
    return result
""",
    fixed_code="""\
def target(values):
    \"\"\"Return indices of values that are effectively zero (within tolerance).\"\"\"
    result = []
    for i, v in enumerate(values):
        if abs(v) < 1e-10:
            result.append(i)
    return result
""",
    test_code="""\
from bagel_target import target

def test_integers():
    assert target([1, 0, 2, 0]) == [1, 3]

def test_floats():
    assert target([1.0, 0.0, 2.0]) == [1]

def test_near_zero():
    \"\"\"Very small floats should be treated as zero.\"\"\"
    assert target([1e-15, 1.0, 1e-14]) == [0, 2]

def test_negative_near_zero():
    assert target([-1e-15]) == [0]

def test_no_zeros():
    assert target([1, 2, 3]) == []

def test_empty():
    assert target([]) == []
""",
    description="Fix is_zero check: should use tolerance for floating-point comparison.",
    target_file="bagel_target.py",
    family="sympy",
    faulty_belief="Exact equality (==) works for floating-point zero.",
))

# ── 5. scikit-learn: validate params edge case ──────────────────────
TASKS.append(make_task(
    task_id="sklearn_params_001",
    name="SWE-bench: sklearn validate parameter type",
    buggy_code="""\
def target(params, allowed_types):
    \"\"\"Validate that all params have values matching allowed types.\"\"\"
    errors = []
    for key, value in params.items():
        if type(value) not in allowed_types:
            errors.append(f"{key}: expected {allowed_types}, got {type(value).__name__}")
    return errors
""",
    fixed_code="""\
def target(params, allowed_types):
    \"\"\"Validate that all params have values matching allowed types.\"\"\"
    errors = []
    for key, value in params.items():
        if not isinstance(value, tuple(allowed_types)):
            errors.append(f"{key}: expected {allowed_types}, got {type(value).__name__}")
    return errors
""",
    test_code="""\
from bagel_target import target

def test_valid_params():
    errors = target({"a": 1, "b": "hello"}, {int, str})
    assert errors == []

def test_invalid_param():
    errors = target({"a": "wrong"}, {int})
    assert len(errors) == 1
    assert "a" in errors[0]

def test_bool_is_int():
    \"\"\"bool is a subclass of int and should be accepted when int is allowed.\"\"\"
    errors = target({"flag": True}, {int})
    assert errors == [], f"bool should be accepted as int: {errors}"

def test_none_not_accepted():
    errors = target({"x": None}, {int, str})
    assert len(errors) == 1

def test_float_not_int():
    errors = target({"x": 1.5}, {int})
    assert len(errors) == 1
""",
    description="Fix param validation: isinstance should be used instead of type() for subclass support.",
    target_file="bagel_target.py",
    family="sklearn",
    faulty_belief="type() check handles subclasses correctly.",
))

# ── 6. Matplotlib: tick formatting edge case ─────────────────────────
TASKS.append(make_task(
    task_id="mpl_ticks_001",
    name="SWE-bench: matplotlib tick label formatting",
    buggy_code="""\
def target(values, decimals=2):
    \"\"\"Format numeric values as tick labels.\"\"\"
    result = []
    for v in values:
        formatted = f"{v:.{decimals}f}"
        result.append(formatted)
    return result
""",
    fixed_code="""\
def target(values, decimals=2):
    \"\"\"Format numeric values as tick labels.\"\"\"
    result = []
    for v in values:
        formatted = f"{v:.{decimals}f}"
        if '.' in formatted:
            formatted = formatted.rstrip('0')
            if formatted.endswith('.'):
                formatted += '0'
        result.append(formatted)
    return result
""",
    test_code="""\
from bagel_target import target

def test_normal():
    assert target([1.0, 2.5, 3.14]) == ["1.0", "2.5", "3.14"]

def test_negative():
    assert target([-1.5]) == ["-1.5"]

def test_zero():
    assert target([0.0]) == ["0.0"]

def test_trailing_zeros_stripped():
    \"\"\"Trailing zeros after decimal should be stripped, except minimum.\"\"\"
    result = target([1.10, 2.00, 3.50])
    assert result == ["1.1", "2.0", "3.5"], f"Got {result}"

def test_empty():
    assert target([]) == []
""",
    description="Fix tick label formatting: strip unnecessary trailing zeros.",
    target_file="bagel_target.py",
    family="matplotlib",
    faulty_belief="f-string formatting produces the most readable tick labels.",
))

# ── 7. Django: parse_datetime timezone handling ─────────────────────
TASKS.append(make_task(
    task_id="django_datetime_001",
    name="SWE-bench: Django parse_datetime None handling",
    buggy_code="""\
def target(date_strings):
    \"\"\"Parse a list of ISO datetime strings. Return list of parsed dicts.\"\"\"
    result = []
    for s in date_strings:
        parts = s.split("T")
        date_part = parts[0]
        time_part = parts[1] if len(parts) > 1 else "00:00"
        result.append({"date": date_part, "time": time_part})
    return result
""",
    fixed_code="""\
def target(date_strings):
    \"\"\"Parse a list of ISO datetime strings. Return list of parsed dicts.\"\"\"
    result = []
    for s in date_strings:
        if s is None:
            continue
        parts = s.split("T")
        date_part = parts[0]
        time_part = parts[1] if len(parts) > 1 else "00:00"
        result.append({"date": date_part, "time": time_part})
    return result
""",
    test_code="""\
from bagel_target import target

def test_full_datetime():
    result = target(["2024-01-15T10:30:00"])
    assert result == [{"date": "2024-01-15", "time": "10:30:00"}]

def test_date_only():
    result = target(["2024-01-15"])
    assert result == [{"date": "2024-01-15", "time": "00:00"}]

def test_multiple():
    result = target(["2024-01-15T10:30:00", "2024-02-20"])
    assert len(result) == 2
    assert result[1]["time"] == "00:00"

def test_none_in_list():
    \"\"\"None values should be skipped, not crash.\"\"\"
    result = target(["2024-01-15", None, "2024-03-01"])
    assert len(result) == 2
    assert result[0]["date"] == "2024-01-15"
    assert result[1]["date"] == "2024-03-01"
""",
    description="Fix datetime parser: None values in input list should be skipped.",
    target_file="bagel_target.py",
    family="django",
    faulty_belief="All items in the list are valid datetime strings.",
))

# ── 8. Flask: JSON response content type ────────────────────────────
TASKS.append(make_task(
    task_id="flask_json_001",
    name="SWE-bench: Flask JSON response header",
    buggy_code="""\
def target(data, status=200):
    \"\"\"Create a JSON response tuple (body, status, headers).\"\"\"
    import json
    body = json.dumps(data)
    headers = {"Content-Type": "text/html"}
    return (body, status, headers)
""",
    fixed_code="""\
def target(data, status=200):
    \"\"\"Create a JSON response tuple (body, status, headers).\"\"\"
    import json
    body = json.dumps(data)
    headers = {"Content-Type": "application/json"}
    return (body, status, headers)
""",
    test_code="""\
from bagel_target import target

def test_basic_response():
    body, status, headers = target({"message": "hello"})
    assert status == 200
    assert "application/json" in headers["Content-Type"]

def test_error_response():
    body, status, headers = target({"error": "not found"}, status=404)
    assert status == 404
    assert "application/json" in headers["Content-Type"]

def test_empty_body():
    body, status, headers = target({})
    assert body == "{}"
    assert "application/json" in headers["Content-Type"]

def test_list_response():
    body, status, headers = target([1, 2, 3])
    assert "application/json" in headers["Content-Type"]
""",
    description="Fix JSON response: Content-Type should be application/json, not text/html.",
    target_file="bagel_target.py",
    family="flask",
    faulty_belief="Default content type for API responses is text/html.",
))


def main():
    suite_path = ROOT / "examples" / "swebench_pilot_suite.json"
    suite = {"tasks": TASKS}
    suite_path.write_text(json.dumps(suite, indent=2))
    print(f"Written {len(TASKS)} SWE-bench pilot tasks to {suite_path}")

    config = """\
suite_id: swebench_pilot_core
description: >
  SWE-bench Pilot: 8 tasks from real open-source projects (Django, Flask,
  Requests, SymPy, scikit-learn, Matplotlib). Standalone single-file tasks
  derived from real bug patterns.

sources:
  - name: swebench_pilot
    format: bagel_json
    path: ../examples/swebench_pilot_suite.json

agents:
  - name: bagel_full
    kind: bagel_full
    budget_iterations: 3
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
  - name: bagel_no_probe
    kind: bagel_no_probe
    budget_iterations: 3
  - name: bagel_no_safe_revision
    kind: bagel_no_safe_revision
    budget_iterations: 3
  - name: bagel_linear_evidence
    kind: bagel_linear_evidence
    budget_iterations: 3

output: runs/phase4_swebench_pilot_report.json
"""
    config_path = ROOT / "configs" / "swebench_pilot_core.yaml"
    config_path.write_text(config)
    print(f"Written config to {config_path}")

    # Verify all tasks
    print("\nVerifying tasks...")
    all_ok = True
    for t in TASKS:
        if not verify_task(t):
            all_ok = False
    if all_ok:
        print(f"\nAll {len(TASKS)} tasks verified: buggy fails, fix passes.")
    else:
        print("\nSome tasks failed verification!")
        return 1
    return 0


if __name__ == "__main__":
    exit(main())
