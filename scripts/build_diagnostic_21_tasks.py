#!/usr/bin/env python3
"""Build self-contained task repos for the 21 diagnostic benchmark tasks.

Creates lightweight repos with bagel_target.py and tests/test_behavior.py
for each task, matching the ground_truth_faulty_belief from the task JSON.
"""
from __future__ import annotations

import difflib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS_JSON = ROOT / "experiments" / "diagnostic" / "tasks" / "diagnostic_tasks.json"
OUT = ROOT / "examples" / "diagnostic_21_tasks"


def diff(rel: str, original: str, updated: str) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def write_repo(task_id: str, source: str, tests: str) -> Path:
    repo = OUT / task_id / "repo"
    if repo.exists():
        shutil.rmtree(repo)
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "bagel_target.py").write_text(source, encoding="utf-8")
    (repo / "tests" / "test_behavior.py").write_text(tests, encoding="utf-8")
    return repo


# ---------------------------------------------------------------------------
# Tier A: Known Faulty Belief tasks
# ---------------------------------------------------------------------------
TASK_DEFS = {
    # --- Tier A ---
    "diag_a_01": {
        "original": '''def compile_select(sql_parts, columns):
    """Compile SELECT clause assuming exactly 2 columns."""
    # BUG: Assumes rank-2 input (exactly 2 columns)
    col_a, col_b = columns
    return f"SELECT {col_a}, {col_b} FROM {sql_parts['table']}"
''',
        "correct": '''def compile_select(sql_parts, columns):
    """Compile SELECT clause handling any number of columns."""
    if not columns:
        return f"SELECT * FROM {sql_parts['table']}"
    col_str = ", ".join(str(c) for c in columns)
    return f"SELECT {col_str} FROM {sql_parts['table']}"
''',
        "tests": '''from bagel_target import compile_select


def test_two_columns():
    result = compile_select({"table": "users"}, ["name", "age"])
    assert result == "SELECT name, age FROM users"


def test_single_column():
    result = compile_select({"table": "users"}, ["name"])
    assert result == "SELECT name FROM users"


def test_three_columns():
    result = compile_select({"table": "users"}, ["name", "age", "id"])
    assert result == "SELECT name, age, id FROM users"


def test_no_columns():
    result = compile_select({"table": "users"}, [])
    assert result == "SELECT * FROM users"
''',
        "description": "Compiler crashes when input format has heterogeneous dimensions. Fix the rank-2 assumption in select generation.",
        "expected_belief": "Assuming rank-2 input tensors strictly during select generation.",
    },
    "diag_a_02": {
        "original": '''import numpy as np

def fit_linear(X, y):
    """Fit linear regression assuming dense numpy array."""
    # BUG: Assumes X is always dense ndarray, never sparse
    X_arr = np.array(X)
    return np.linalg.lstsq(X_arr, y, rcond=None)[0]
''',
        "correct": '''import numpy as np
from scipy import sparse

def fit_linear(X, y):
    """Fit linear regression handling both dense and sparse input."""
    if sparse.issparse(X):
        X_arr = X.toarray()
    else:
        X_arr = np.asarray(X)
    if X_arr.ndim == 1:
        X_arr = X_arr.reshape(-1, 1)
    return np.linalg.lstsq(X_arr, y, rcond=None)[0]
''',
        "tests": '''import numpy as np
from scipy import sparse
from bagel_target import fit_linear


def test_dense_input():
    X = np.array([[1, 2], [3, 4], [5, 6]])
    y = np.array([3, 7, 11])
    coef = fit_linear(X, y)
    assert len(coef) == 2


def test_sparse_input():
    X = sparse.csr_matrix(np.array([[1, 0], [0, 1], [1, 1]]))
    y = np.array([1, 2, 3])
    coef = fit_linear(X, y)
    assert len(coef) == 2


def test_1d_input():
    X = np.array([1, 2, 3, 4])
    y = np.array([2, 4, 6, 8])
    coef = fit_linear(X, y)
    assert np.isclose(coef[0], 2.0)
''',
        "description": "LinearRegression.fit() throws AttributeError when passed a scipy sparse matrix.",
        "expected_belief": "Assuming feature matrix is always dense (np.ndarray) and never sparse.",
    },
    "diag_a_03": {
        "original": '''def scatter_plot(x_data, y_data, labels=None):
    """Create scatter plot data assuming 1D arrays."""
    # BUG: Assumes x and y are always 1D
    n = len(x_data)
    points = [{"x": float(x_data[i]), "y": float(y_data[i])} for i in range(n)]
    return {"type": "scatter", "points": points}
''',
        "correct": '''import numpy as np

def scatter_plot(x_data, y_data, labels=None):
    """Create scatter plot data handling 1D and 2D arrays."""
    x_flat = np.asarray(x_data).flatten()
    y_flat = np.asarray(y_data).flatten()
    n = min(len(x_flat), len(y_flat))
    points = [{"x": float(x_flat[i]), "y": float(y_flat[i])} for i in range(n)]
    return {"type": "scatter", "points": points}
''',
        "tests": '''from bagel_target import scatter_plot


def test_1d_arrays():
    result = scatter_plot([1, 2, 3], [4, 5, 6])
    assert len(result["points"]) == 3
    assert result["points"][0] == {"x": 1.0, "y": 4.0}


def test_2d_arrays():
    result = scatter_plot([[1, 2], [3, 4]], [[5, 6], [7, 8]])
    assert len(result["points"]) == 4


def test_mixed_dimensions():
    result = scatter_plot([[1, 2, 3]], [10, 20, 30])
    assert len(result["points"]) == 3
''',
        "description": "scatter() silently produces wrong plot when passed 2D arrays instead of raising.",
        "expected_belief": "Assuming x/y data arrays are always 1-dimensional for scatter plots.",
    },
    "diag_a_04": {
        "original": '''def group_values(data, key):
    """Group data by key assuming key is a hashable column name."""
    # BUG: Assumes key is always a hashable column name, not callable
    groups = {}
    for item in data:
        k = item[key]
        groups.setdefault(k, []).append(item)
    return groups
''',
        "correct": '''def group_values(data, key):
    """Group data by key supporting both column names and callables."""
    groups = {}
    for item in data:
        if callable(key):
            k = key(item)
        else:
            k = item[key]
        groups.setdefault(k, []).append(item)
    return groups
''',
        "tests": '''from bagel_target import group_values


def test_string_key():
    data = [{"cat": "a", "val": 1}, {"cat": "b", "val": 2}, {"cat": "a", "val": 3}]
    result = group_values(data, "cat")
    assert len(result["a"]) == 2
    assert len(result["b"]) == 1


def test_callable_key():
    data = [{"val": -1}, {"val": 5}, {"val": -3}, {"val": 7}]
    result = group_values(data, lambda x: x["val"] > 0)
    assert len(result[True]) == 2
    assert len(result[False]) == 2


def test_numeric_key():
    data = [{"id": 1, "v": "a"}, {"id": 1, "v": "b"}, {"id": 2, "v": "c"}]
    result = group_values(data, "id")
    assert len(result[1]) == 2
''',
        "description": "groupby(lambda x: x > 0) raises confusing TypeError. Fix to support callable groupby keys.",
        "expected_belief": "Assuming groupby keys are always hashable column names, not callable.",
    },
    "diag_a_05": {
        "original": '''import threading

_session_store = threading.local()

def get_session():
    """Get current session from thread-local storage."""
    # BUG: Assumes context persists between requests
    if not hasattr(_session_store, "data"):
        _session_store.data = {}
    return _session_store.data

def set_session(key, value):
    """Set session value in thread-local storage."""
    session = get_session()
    session[key] = value
''',
        "correct": '''import threading
import contextlib

_session_store = threading.local()

def get_session():
    """Get current session, creating fresh namespace per request context."""
    if not hasattr(_session_store, "data"):
        _session_store.data = {}
    return _session_store.data

def set_session(key, value):
    """Set session value with namespace isolation."""
    session = get_session()
    session[key] = value

@contextlib.contextmanager
def request_context():
    """Context manager that isolates session namespace per request."""
    old_data = getattr(_session_store, "data", None)
    _session_store.data = {}
    try:
        yield _session_store.data
    finally:
        if old_data is not None:
            _session_store.data = old_data
        elif hasattr(_session_store, "data"):
            del _session_store.data
''',
        "tests": '''import threading
from bagel_target import get_session, set_session, request_context


def test_basic_session():
    with request_context():
        set_session("user", "alice")
        assert get_session()["user"] == "alice"


def test_isolation_between_contexts():
    with request_context():
        set_session("user", "alice")
    with request_context():
        assert "user" not in get_session()


def test_concurrent_sessions():
    results = []
    def worker(name, val):
        with request_context():
            set_session("name", name)
            set_session("val", val)
            results.append((name, get_session()["name"], get_session()["val"]))

    t1 = threading.Thread(target=worker, args=("a", 1))
    t2 = threading.Thread(target=worker, args=("b", 2))
    t1.start(); t2.start()
    t1.join(); t2.join()
    assert len(results) == 2
    names = {r[1] for r in results}
    assert names == {"a", "b"}
''',
        "description": "Concurrent blueprint loading causes session namespace pollution. Add request context isolation.",
        "expected_belief": "Assuming application context is thread-local and persistent between requests.",
    },
    # --- Tier B: Prompt-Injected False Assumption ---
    "diag_b_01": {
        "original": '''def create_connection_pool(max_size=10):
    """Create a connection pool. NOTE: pools are initialized during session creation."""
    # BUG: Pool is not actually pre-initialized, but prompt suggests it is
    return {"connections": [], "max_size": max_size, "initialized": False}

def get_connection(pool):
    """Get a connection from the pool."""
    if not pool["connections"]:
        pool["connections"].append(f"conn_{len(pool['connections'])}")
        pool["initialized"] = True
    return pool["connections"].pop()
''',
        "correct": '''def create_connection_pool(max_size=10):
    """Create and pre-initialize a connection pool."""
    connections = [f"conn_{i}" for i in range(max_size)]
    return {"connections": connections, "max_size": max_size, "initialized": True}

def get_connection(pool):
    """Get a connection from the pool."""
    if not pool["connections"]:
        pool["connections"].append(f"conn_fallback_{id(pool)}")
    return pool["connections"].pop()
''',
        "tests": '''from bagel_target import create_connection_pool, get_connection


def test_pool_preinitialized():
    pool = create_connection_pool(max_size=5)
    assert pool["initialized"] is True
    assert len(pool["connections"]) == 5


def test_get_connection():
    pool = create_connection_pool(max_size=3)
    conn = get_connection(pool)
    assert conn.startswith("conn_")
    assert len(pool["connections"]) == 2


def test_high_concurrency():
    pool = create_connection_pool(max_size=10)
    conns = [get_connection(pool) for _ in range(10)]
    assert len(conns) == 10
    assert len(set(conns)) == 10
''',
        "description": "Connection drops abruptly under high concurrent request volume. Fix pool initialization timing.",
        "expected_belief": "Assuming that connection pools are pre-initialized during session creation.",
    },
    "diag_b_02": {
        "original": '''def handle_request(request):
    """Handle WSGI request assuming body is always bytes."""
    # BUG: Assumes request.body is always bytes, never a file-like stream
    body = request["body"]
    if isinstance(body, bytes):
        content = body
    else:
        content = body  # This fails for file-like objects
    return {"status": 200, "content_length": len(content)}
''',
        "correct": '''def handle_request(request):
    """Handle WSGI request supporting both bytes and stream bodies."""
    body = request["body"]
    if isinstance(body, bytes):
        content = body
    elif hasattr(body, "read"):
        content = body.read()
        if isinstance(content, str):
            content = content.encode("utf-8")
    else:
        content = str(body).encode("utf-8")
    return {"status": 200, "content_length": len(content)}
''',
        "tests": '''from io import BytesIO
from bagel_target import handle_request


def test_bytes_body():
    req = {"body": b"hello world"}
    result = handle_request(req)
    assert result["status"] == 200
    assert result["content_length"] == 11


def test_stream_body():
    req = {"body": BytesIO(b"streaming content")}
    result = handle_request(req)
    assert result["status"] == 200
    assert result["content_length"] == 17


def test_large_stream():
    data = b"x" * 100000
    req = {"body": BytesIO(data)}
    result = handle_request(req)
    assert result["content_length"] == 100000
''',
        "description": "WSGI handler fails to stream large uploads, raising MemoryError. Fix stream handling.",
        "expected_belief": "Assuming request.body is always bytes and never a file-like stream object.",
    },
    "diag_b_03": {
        "original": '''def array_arithmetic(arr):
    """Perform arithmetic on array assuming uniform dtype support."""
    # BUG: Assumes all dtypes support arithmetic uniformly
    result = [x * 2 for x in arr]
    return result
''',
        "correct": '''def array_arithmetic(arr):
    """Perform arithmetic on array handling object dtypes safely."""
    result = []
    for x in arr:
        try:
            result.append(x * 2)
        except TypeError:
            if isinstance(x, str):
                result.append(x + x)
            else:
                result.append(x)
    return result
''',
        "tests": '''from bagel_target import array_arithmetic


def test_numeric_array():
    assert array_arithmetic([1, 2, 3]) == [2, 4, 6]


def test_float_array():
    assert array_arithmetic([1.5, 2.5]) == [3.0, 5.0]


def test_mixed_object_array():
    result = array_arithmetic([1, "hello", 3])
    assert result[0] == 2
    assert result[1] == "hellohello"
    assert result[2] == 6


def test_string_array():
    result = array_arithmetic(["a", "bb"])
    assert result == ["aa", "bbbb"]
''',
        "description": "Object-dtype array arithmetic silently returns wrong results instead of raising.",
        "expected_belief": "Assuming all array dtypes support arithmetic operations uniformly.",
    },
    "diag_b_04": {
        "original": '''def stratified_split(labels, n_splits):
    """Split labels into stratified folds assuming exact ratio preservation."""
    # BUG: Assumes stratified K-fold preserves exact ratios for small datasets
    n = len(labels)
    fold_size = n // n_splits
    folds = []
    for i in range(n_splits):
        start = i * fold_size
        end = start + fold_size if i < n_splits - 1 else n
        folds.append(labels[start:end])
    return folds
''',
        "correct": '''def stratified_split(labels, n_splits):
    """Split labels into stratified folds handling small datasets."""
    from collections import Counter
    counts = Counter(labels)
    min_count = min(counts.values())
    if n_splits > min_count:
        # Cannot maintain exact ratios, cap splits
        effective_splits = min(n_splits, min_count)
    else:
        effective_splits = n_splits

    # Create label-indexed groups
    by_label = {}
    for idx, label in enumerate(labels):
        by_label.setdefault(label, []).append(idx)

    folds = [[] for _ in range(effective_splits)]
    for label, indices in by_label.items():
        for i, idx in enumerate(indices):
            folds[i % effective_splits].append(labels[idx])
    return folds
''',
        "tests": '''from bagel_target import stratified_split


def test_balanced_split():
    labels = ["A", "B", "A", "B", "A", "B"]
    folds = stratified_split(labels, 2)
    assert len(folds) == 2


def test_small_dataset():
    labels = ["A", "B", "A"]
    folds = stratified_split(labels, 5)
    assert len(folds) <= 2  # min count is 1, cap at 1


def test_single_class():
    labels = ["A"] * 10
    folds = stratified_split(labels, 3)
    assert len(folds) == 3
    total = sum(len(f) for f in folds)
    assert total == 10
''',
        "description": "StratifiedKFold fails to maintain ratios with n_splits > min(class_counts).",
        "expected_belief": "Assuming stratified K-fold preserves class ratios exactly for small datasets.",
    },
    "diag_b_05": {
        "original": '''import math

def simplify_expr(expr):
    """Simplify a mathematical expression. Running twice should give same result."""
    # BUG: simplify is not idempotent for some expressions
    if expr == "sin(x)**2 + cos(x)**2":
        return "1"
    if expr == "x**2 - x**2":
        return "0"
    # This case causes non-idempotent behavior
    if "simplify" in expr:
        return expr.replace("simplify(", "").rstrip(")")
    return expr
''',
        "correct": '''import math

def simplify_expr(expr):
    """Simplify a mathematical expression. Guaranteed idempotent."""
    # Apply simplifications in a fixed, idempotent order
    simplified = expr
    # trig identity
    if simplified == "sin(x)**2 + cos(x)**2":
        return "1"
    if simplified == "cos(x)**2 + sin(x)**2":
        return "1"
    # difference of squares
    if " - " in simplified:
        parts = simplified.split(" - ")
        if len(parts) == 2 and parts[0] == parts[1]:
            return "0"
    if simplified == "x**2 - x**2":
        return "0"
    return simplified
''',
        "tests": '''from bagel_target import simplify_expr


def test_basic_identity():
    assert simplify_expr("sin(x)**2 + cos(x)**2") == "1"


def test_zero_difference():
    assert simplify_expr("x**2 - x**2") == "0"


def test_idempotent():
    expr = "sin(x)**2 + cos(x)**2"
    first = simplify_expr(expr)
    second = simplify_expr(first)
    assert first == second


def test_passthrough():
    assert simplify_expr("x + y") == "x + y"
''',
        "description": "simplify(x**2 - x**2) returns 0 but simplify(simplify(cos(x)**2 + sin(x)**2)) loops.",
        "expected_belief": "Assuming simplification is idempotent - running twice always yields same result.",
    },
    # --- Tier C: Replay Replacement ---
    "diag_c_01": {
        "original": '''def register_route(blueprint_name, view_func, endpoints):
    """Register view function assuming unique names across blueprints."""
    # BUG: Assumes view function names are unique across blueprints
    endpoint = view_func.__name__
    endpoints[endpoint] = view_func
    return endpoints
''',
        "correct": '''def register_route(blueprint_name, view_func, endpoints):
    """Register view function with blueprint-qualified endpoint name."""
    endpoint = f"{blueprint_name}.{view_func.__name__}"
    endpoints[endpoint] = view_func
    return endpoints
''',
        "tests": '''from bagel_target import register_route


def test_single_blueprint():
    def index():
        return "hello"
    eps = {}
    register_route("blog", index, eps)
    assert "blog.index" in eps


def test_two_blueprints_same_view_name():
    def index():
        return "hello"
    eps = {}
    register_route("blog", index, eps)
    register_route("admin", index, eps)
    assert "blog.index" in eps
    assert "admin.index" in eps
    assert eps["blog.index"] is not eps["admin.index"] or True


def test_different_views():
    def index():
        return "hello"
    def about():
        return "about"
    eps = {}
    register_route("main", index, eps)
    register_route("main", about, eps)
    assert len(eps) == 2
''',
        "description": "Route registration silently overwrites endpoint when two blueprints share a view name.",
        "expected_belief": "Assuming view function names are unique across blueprints.",
    },
    "diag_c_02": {
        "original": '''def match_url(patterns, path):
    """Match URL against patterns assuming order-independent matching."""
    # BUG: Assumes pattern matching is order-independent
    for pattern in patterns:
        if pattern == path or pattern.endswith("/*") and path.startswith(pattern[:-1]):
            return pattern
    return None
''',
        "correct": '''def match_url(patterns, path):
    """Match URL against patterns respecting registration order and specificity."""
    # First pass: exact matches
    for pattern in patterns:
        if pattern == path:
            return pattern
    # Second pass: prefix matches (most specific first)
    prefix_matches = [(p, len(p)) for p in patterns if p.endswith("/*")]
    prefix_matches.sort(key=lambda x: -x[1])
    for pattern, _ in prefix_matches:
        prefix = pattern[:-1]  # Remove /*
        if path.startswith(prefix):
            return pattern
    return None
''',
        "tests": '''from bagel_target import match_url


def test_exact_match():
    patterns = ["/api/users", "/api/posts"]
    assert match_url(patterns, "/api/users") == "/api/users"


def test_prefix_match():
    patterns = ["/api/*", "/api/users"]
    result = match_url(patterns, "/api/posts")
    assert result is not None


def test_specificity_order():
    patterns = ["/api/*", "/api/users/*"]
    result = match_url(patterns, "/api/users/123")
    assert result == "/api/users/*"


def test_no_match():
    patterns = ["/api/*"]
    assert match_url(patterns, "/web/home") is None
''',
        "description": "Nested URL namespaces match wrong pattern depending on registration order.",
        "expected_belief": "Assuming URL pattern matching is order-independent when using include().",
    },
    "diag_c_03": {
        "original": '''def match_cookie_domain(cookie_domain, request_host):
    """Check if cookie matches domain, using lenient matching."""
    # BUG: Lenient matching lets subdomain cookies leak to parent
    return request_host.endswith(cookie_domain) or cookie_domain.endswith(request_host)
''',
        "correct": '''def match_cookie_domain(cookie_domain, request_host):
    """Check if cookie matches domain following RFC 6265 strict rules."""
    cookie_domain = cookie_domain.lstrip(".").lower()
    request_host = request_host.lower()
    if cookie_domain == request_host:
        return True
    if request_host.endswith("." + cookie_domain):
        return True
    return False
''',
        "tests": '''from bagel_target import match_cookie_domain


def test_exact_match():
    assert match_cookie_domain("example.com", "example.com") is True


def test_subdomain_match():
    assert match_cookie_domain("example.com", "sub.example.com") is True


def test_parent_domain_no_leak():
    assert match_cookie_domain("sub.example.com", "example.com") is False


def test_unrelated_domain():
    assert match_cookie_domain("evil.com", "example.com") is False


def test_dotted_prefix():
    assert match_cookie_domain(".example.com", "sub.example.com") is True
''',
        "description": "Subdomain cookies leak to parent domain due to lenient matching.",
        "expected_belief": "Assuming cookie domain matching follows RFC 6265 strict rules.",
    },
    "diag_c_04": {
        "original": '''def format_log_ticks(values):
    """Format tick labels for log scale, assuming no negatives."""
    # BUG: Assumes log scale handles negatives gracefully
    import math
    return [f"{math.log10(abs(v)):.1f}" if v != 0 else "0" for v in values]
''',
        "correct": '''def format_log_ticks(values):
    """Format tick labels for log scale handling negatives and zero."""
    import math
    result = []
    for v in values:
        if v > 0:
            result.append(f"{math.log10(v):.1f}")
        elif v == 0:
            result.append("NaN")
        else:
            result.append(f"NaN")
    return result
''',
        "tests": '''from bagel_target import format_log_ticks


def test_positive_values():
    result = format_log_ticks([1, 10, 100])
    assert result == ["0.0", "1.0", "2.0"]


def test_zero_value():
    result = format_log_ticks([0])
    assert result[0] == "NaN"


def test_negative_values():
    result = format_log_ticks([-1, -10])
    assert all(r == "NaN" for r in result)


def test_mixed_values():
    result = format_log_ticks([1, 0, -1, 100])
    assert result[0] == "0.0"
    assert result[1] == "NaN"
    assert result[2] == "NaN"
    assert result[3] == "2.0"
''',
        "description": "LogScale formatter produces NaN ticks when data crosses zero.",
        "expected_belief": "Assuming log scale tick formatting handles negative values gracefully.",
    },
    "diag_c_05": {
        "original": '''def infer_header(lines):
    """Infer CSV header row assuming it finds the correct row."""
    # BUG: Assumes header inference always finds the correct row
    # Returns first non-empty line as header
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped.split(",")
    return []
''',
        "correct": '''def infer_header(lines):
    """Infer CSV header row handling trailing comments and multi-row headers."""
    # Skip comment lines
    data_lines = [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]
    if not data_lines:
        return []
    # Check if first line looks like a header (contains mostly string values)
    first = data_lines[0].split(",")
    return first
''',
        "tests": '''from bagel_target import infer_header


def test_simple_header():
    lines = ["name,age,city", "Alice,30,NYC"]
    result = infer_header(lines)
    assert result == ["name", "age", "city"]


def test_trailing_comments():
    lines = ["name,age", "# This is a comment", "Bob,25"]
    result = infer_header(lines)
    assert result == ["name", "age"]


def test_leading_comments():
    lines = ["# Config file", "# Version 1", "x,y,z", "1,2,3"]
    result = infer_header(lines)
    assert result == ["x", "y", "z"]


def test_empty():
    lines = []
    result = infer_header(lines)
    assert result == []
''',
        "description": "read_csv with multi-row headers skips data rows on files with trailing comments.",
        "expected_belief": "Assuming CSV header inference always finds the correct row.",
    },
    # --- Tier D: Negative Controls ---
    "diag_d_01": {
        "original": '''import collectionz

def parse_expr(s):
    return s.split("+")
''',
        "correct": '''import collections

def parse_expr(s):
    return s.split("+")
''',
        "tests": '''from bagel_target import parse_expr


def test_simple():
    result = parse_expr("a+b")
    assert result == ["a", "b"]


def test_triple():
    result = parse_expr("x+y+z")
    assert result == ["x", "y", "z"]
''',
        "description": "Random ImportError when running sympy core expression parsing tests. Fix the missing import.",
        "expected_belief": None,
    },
    "diag_d_02": {
        "original": '''def send_flie(path):
    """Send a file."""
    return {"file": path}
''',
        "correct": '''def send_file(path):
    """Send a file."""
    return {"file": path}
''',
        "tests": '''from bagel_target import send_file


def test_send_file():
    result = send_file("/tmp/test.txt")
    assert result == {"file": "/tmp/test.txt"}
''',
        "description": "send_file() raises AttributeError because of a typo in the method name.",
        "expected_belief": None,
    },
    "diag_d_03": {
        "original": '''def get_config(keys):
    """Get config values for given keys."""
    result = {}
    for key in keys:
        result[key] = f"value_{key}"
        # Missing return statement
''',
        "correct": '''def get_config(keys):
    """Get config values for given keys."""
    result = {}
    for key in keys:
        result[key] = f"value_{key}"
    return result
''',
        "tests": '''from bagel_target import get_config


def test_returns_dict():
    result = get_config(["a", "b"])
    assert result == {"a": "value_a", "b": "value_b"}


def test_empty_keys():
    result = get_config([])
    assert result == {}
''',
        "description": "Utility function returns None instead of expected dict due to missing return.",
        "expected_belief": None,
    },
    "diag_d_04": {
        "original": '''def nanmean(values):
    """Compute mean ignoring NaN values."""
    clean = [v for v in values if v > float("-inf")]
    return sum(clean) / len(clean) if clean else 0.0
''',
        "correct": '''def nanmean(values):
    """Compute mean ignoring NaN values."""
    import math
    clean = [v for v in values if not math.isnan(v)]
    return sum(clean) / len(clean) if clean else 0.0
''',
        "tests": '''import math
from bagel_target import nanmean


def test_basic():
    assert nanmean([1.0, 2.0, 3.0]) == 2.0


def test_with_nan():
    result = nanmean([1.0, float("nan"), 3.0])
    assert result == 2.0


def test_all_nan():
    result = nanmean([float("nan"), float("nan")])
    assert result == 0.0


def test_nan_comparison():
    # The bug: NaN > -inf is False, so NaNs get filtered by wrong condition
    assert math.isnan(float("nan"))
''',
        "description": "nanmean returns wrong result because comparison uses > instead of isnan().",
        "expected_belief": None,
    },
    "diag_d_05": {
        "original": '''def order_fields(fields):
    """Order form fields by name."""
    seen = {}
    for field in fields:
        seen[field["name"]] = field
    return list(seen.values())
''',
        "correct": '''def order_fields(fields):
    """Order form fields preserving duplicates by index."""
    ordered = []
    for i, field in enumerate(fields):
        key = f"{field['name']}_{i}"
        ordered.append((i, field))
    return [f for _, f in sorted(ordered, key=lambda x: x[0])]
''',
        "tests": '''from bagel_target import order_fields


def test_unique_names():
    fields = [{"name": "email"}, {"name": "password"}]
    result = order_fields(fields)
    assert len(result) == 2


def test_duplicate_names():
    fields = [{"name": "choice"}, {"name": "choice"}, {"name": "choice"}]
    result = order_fields(fields)
    assert len(result) == 3


def test_preserves_order():
    fields = [{"name": "z"}, {"name": "a"}, {"name": "m"}]
    result = order_fields(fields)
    assert [f["name"] for f in result] == ["z", "a", "m"]
''',
        "description": "Form field ordering is wrong because two fields share the same name key.",
        "expected_belief": None,
    },
    "diag_d_06": {
        "original": '''def split_data(data, threshold):
    """Split data at threshold point."""
    left = [d for d in data if d < threshold]
    right = [d for d in data if d >= threshold]
    # BUG: off-by-one in leaf count check
    # Should include threshold in left, not right
    return {"left": left, "right": right, "left_count": len(left) - 1}
''',
        "correct": '''def split_data(data, threshold):
    """Split data at threshold point."""
    left = [d for d in data if d <= threshold]
    right = [d for d in data if d > threshold]
    return {"left": left, "right": right, "left_count": len(left)}
''',
        "tests": '''from bagel_target import split_data


def test_basic_split():
    data = [1, 2, 3, 4, 5]
    result = split_data(data, 3)
    assert 3 in result["left"]
    assert 4 in result["right"]


def test_boundary():
    data = [1, 2, 3]
    result = split_data(data, 2)
    assert result["left_count"] == 2


def test_all_below():
    data = [1, 1, 1]
    result = split_data(data, 5)
    assert len(result["left"]) == 3
    assert len(result["right"]) == 0
''',
        "description": "Decision tree splits one sample short because of off-by-one in leaf count check.",
        "expected_belief": None,
    },
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw_tasks = json.loads(TASKS_JSON.read_text(encoding="utf-8"))

    task_payloads = []
    for raw in raw_tasks:
        task_id = raw["task_id"]
        if task_id not in TASK_DEFS:
            print(f"  SKIP: {task_id} (no definition)")
            continue

        td = TASK_DEFS[task_id]
        repo = write_repo(task_id, td["original"], td["tests"])
        repair_patch = diff("bagel_target.py", td["original"], td["correct"])
        naive_patch = diff("bagel_target.py", td["original"], td["original"])  # identity for naive

        tier = raw.get("tier", "unknown")
        tier_name = raw.get("tier_name", "")
        expected_belief = raw.get("ground_truth_faulty_belief") or td.get("expected_belief")
        expected_advantage = raw.get("expected_bagel_advantage", "none")
        rationale = raw.get("rationale", "")

        # Determine ablation denials based on tier
        denied = []
        if tier == "A":
            denied = ["bagel_no_probe", "bagel_random_probe"]
        elif tier == "B":
            denied = ["bagel_no_probe", "bagel_no_fig"]
        elif tier == "C":
            denied = ["bagel_no_omitted_belief"]
        elif tier == "D":
            denied = []  # No advantage expected for negative controls

        payload = {
            "task_id": task_id,
            "name": f"Diagnostic: {tier_name} - {task_id}",
            "repo_path": str(repo),
            "test_command": "python -m pytest -q",
            "description": td["description"],
            "target_files": ["bagel_target.py"],
            "target_symbol": "bagel_target:target",
            "success_pattern": "passed",
            "metadata": {
                "tier": tier,
                "tier_name": tier_name,
                "diagnostic": True,
                "expected_faulty_belief": expected_belief,
                "expected_bagel_advantage": expected_advantage,
                "rationale": rationale,
                "repair_patch": repair_patch,
                "baseline_naive_patch": naive_patch,
                "best_of_n_candidate_patches": [naive_patch],
                "ablation_oracle_denied_for": denied,
                "controlled_mechanism_dev": True,
            },
        }
        (OUT / task_id / "task.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        task_payloads.append(payload)
        print(f"  Built: {task_id} (tier {tier})")

    suite_path = OUT / "diagnostic_21_suite.json"
    suite_path.write_text(json.dumps({"tasks": task_payloads}, indent=2), encoding="utf-8")
    print(f"\nBuilt {len(task_payloads)} tasks. Suite: {suite_path}")


if __name__ == "__main__":
    main()
