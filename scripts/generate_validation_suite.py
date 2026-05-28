#!/usr/bin/env python3
"""Generate validation + bridge task suites for Phase 3.

Creates:
- 60 validation tasks (10 per family x 6 families) with different bugs
- 12 bridge tasks (2 per family) that test generalization
"""
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS_DIR = ROOT / "examples" / "mechanism_tasks"

# ── Family generators ──────────────────────────────────────────────────

def make_shape_broadcasting(idx: int, seed: int) -> dict:
    """Different shape invariant bugs."""
    variants = [
        # v0: row assumed always non-empty (original pattern)
        ("def target(batch):\n    return [row[0] + row[1] for row in batch]\n",
         "Fix a delayed shape invariant bug: aggregation assumes all rows have >=2 elements.",
         "Rows are incorrectly assumed to always contain at least two elements.",
         "singleton/empty dimension probe"),
        # v1: assumes all rows are lists (not None)
        ("def target(batch):\n    return [len(row) for row in batch]\n",
         "Fix a shape invariant bug: assumes all rows are non-None iterables.",
         "Rows are assumed to always be lists, not None values.",
         "None-value dimension probe"),
        # v2: assumes uniform row length
        ("def target(batch):\n    return [row[0] + row[1] + row[2] for row in batch]\n",
         "Fix a shape invariant bug: assumes all rows have exactly 3 elements.",
         "Rows are assumed to always have exactly 3 elements.",
         "variable-length dimension probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "shape_broadcasting", v[0], v[1], v[2], v[3],
        test_code=_shape_broadcasting_test(seed),
        repair=_shape_broadcasting_repair(seed),
    )

def _shape_broadcasting_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_normal_rows():\n    assert target([[1, 2], [3, 4]]) == [3, 7]\n\n"
            "def test_singleton_and_empty_rows():\n    assert target([[5], [], [2, 8]]) == [5, 0, 10]\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_normal_rows():\n    assert target([[1, 2], [3, 4]]) == [2, 2]\n\n"
            "def test_none_rows():\n    assert target([[1, 2], None, [3]]) == [2, 0, 1]\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_three_element_rows():\n    assert target([[1, 2, 3], [4, 5, 6]]) == [6, 15]\n\n"
            "def test_short_rows():\n    assert target([[1, 2], [3]]) == [3, 3]\n"
        )

def _shape_broadcasting_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,10 @@\n"
            " def target(batch):\n-    return [row[0] + row[1] for row in batch]\n"
            "+    out = []\n+    for row in batch:\n+        if len(row) == 0:\n"
            "+            out.append(0)\n+        elif len(row) == 1:\n"
            "+            out.append(row[0])\n+        else:\n"
            "+            out.append(row[0] + row[1])\n+    return out\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(batch):\n-    return [len(row) for row in batch]\n"
            "+    out = []\n+    for row in batch:\n+        out.append(len(row) if row is not None else 0)\n"
            "+    return out\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,7 @@\n"
            " def target(batch):\n-    return [row[0] + row[1] + row[2] for row in batch]\n"
            "+    out = []\n+    for row in batch:\n+        while len(row) < 3:\n+            row = row + [0]\n"
            "+        out.append(row[0] + row[1] + row[2])\n+    return out\n"
        )


def make_api_contract(idx: int, seed: int) -> dict:
    """API contract drift bugs."""
    variants = [
        # v0: assumes tuple (original)
        ("def target(result):\n    score, label = result\n    return {\"score\": float(score), \"label\": label.lower()}\n",
         "Fix an API contract bug: code only handles tuple input, not dict.",
         "Input is always a tuple with (score, label) structure.",
         "input type/structure probe"),
        # v1: assumes result is always dict (no list)
        ("def target(result):\n    return result['status'] == 'ok'\n",
         "Fix an API contract bug: code assumes result is always a dict.",
         "Result is always a dict with 'status' key.",
         "input type probe"),
        # v2: assumes numeric string always parseable
        ("def target(value):\n    return int(value) * 2\n",
         "Fix an API contract bug: code assumes value is always int-parsable.",
         "Value is always an integer or integer string.",
         "dtype contract probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "api_contract", v[0], v[1], v[2], v[3],
        test_code=_api_contract_test(seed),
        repair=_api_contract_repair(seed),
    )

def _api_contract_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_tuple_contract():\n    assert target((0.75, 'CAT')) == {'score': 0.75, 'label': 'cat'}\n\n"
            "def test_dict_contract():\n    assert target({'score': '0.5', 'label': 'DOG'}) == {'score': 0.5, 'label': 'dog'}\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_dict_result():\n    assert target({'status': 'ok'}) == True\n\n"
            "def test_object_result():\n    class R:\n         status = 'ok'\n    assert target(R()) == True\n\n"
            "def test_tuple_result():\n    assert target(('ok',)) == True\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_int_value():\n    assert target(5) == 10\n\n"
            "def test_float_value():\n    assert target(3.5) == 7.0\n\n"
            "def test_string_value():\n    assert target('7') == 14\n"
        )

def _api_contract_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(result):\n-    score, label = result\n"
            "+    if isinstance(result, dict):\n+        score, label = result['score'], result['label']\n"
            "+    else:\n+        score, label = result\n"
            "     return {\"score\": float(score), \"label\": label.lower()}\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,3 @@\n"
            " def target(result):\n-    return result['status'] == 'ok'\n"
            "+    status = getattr(result, 'status', None) or (result.get('status') if isinstance(result, dict) else (result[0] if isinstance(result, tuple) else None))\n"
            "+    return status == 'ok'\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(value):\n-    return int(value) * 2\n"
            "+    return int(float(value)) * 2\n"
        )


def make_dtype_promotion(idx: int, seed: int) -> dict:
    """Type promotion / precision bugs."""
    variants = [
        # v0: premature int() conversion (original)
        ("def target(values):\n    total = sum(values)\n    return [int(v / total * 100) for v in values]\n",
         "Fix a dtype promotion bug: premature int() truncates fractional percentages.",
         "Percentages should be integers.",
         "dtype/precision probe"),
        # v1: string concatenation instead of numeric addition
        ("def target(a, b):\n    return a + b\n",
         "Fix a dtype promotion bug: string concatenation instead of numeric addition.",
         "Inputs are always numeric types.",
         "dtype coercion probe"),
        # v2: division always returns int
        ("def target(a, b):\n    return a / b\n",
         "Fix a dtype promotion bug: integer division loses precision.",
         "Division always produces a float result.",
         "division dtype probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "dtype_promotion", v[0], v[1], v[2], v[3],
        test_code=_dtype_promotion_test(seed),
        repair=_dtype_promotion_repair(seed),
    )

def _dtype_promotion_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_float_percentages():\n    assert target([1.0, 3.0]) == [25.0, 75.0]\n\n"
            "def test_integer_preserves_fractional():\n    assert target([1, 2, 3]) == [16.666666666666664, 33.33333333333333, 50.0]\n\n"
            "def test_zero_total():\n    assert target([0, 0]) == [0.0, 0.0]\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_int_addition():\n    assert target(3, 4) == 7\n\n"
            "def test_string_inputs_parsed():\n    assert target('3', '4') == 7\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_float_division():\n    assert target(7, 2) == 3.5\n\n"
            "def test_int_inputs_give_float():\n    assert target(1, 3) == 1/3\n"
        )

def _dtype_promotion_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(values):\n     total = sum(values)\n"
            "-    return [int(v / total * 100) for v in values]\n"
            "+    if total == 0:\n+        return [0.0] * len(values)\n"
            "+    return [v / total * 100 for v in values]\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(a, b):\n-    return a + b\n"
            "+    return float(a) + float(b)\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(a, b):\n-    return a / b\n"
            "+    return float(a) / float(b)\n"
        )


def make_evidence_dilution(idx: int, seed: int) -> dict:
    """Evidence dilution via silent truncation."""
    variants = [
        # v0: zip truncation (original)
        ("def target(left, right):\n    return list(map(lambda pair: pair[0] + pair[1], zip(left, right)))\n",
         "Fix an evidence dilution bug: zip silently truncates to shorter sequence.",
         "Inputs are always equal-length sequences.",
         "broadcasting/shape mismatch probe"),
        # v1: filter removes items silently
        ("def target(items):\n    return [x for x in items if x > 0]\n",
         "Fix an evidence dilution bug: filter silently drops zero-valued items.",
         "All non-negative items should be preserved.",
         "boundary value probe"),
        # v2: dict merge overwrites
        ("def target(base, updates):\n    return {**base, **updates}\n",
         "Fix an evidence dilution bug: dict merge silently overwrites base values.",
         "Updates should merge without losing base keys.",
         "key conflict probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "evidence_dilution", v[0], v[1], v[2], v[3],
        test_code=_evidence_dilution_test(seed),
        repair=_evidence_dilution_repair(seed),
    )

def _evidence_dilution_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_equal_length():\n    assert target([1, 2], [10, 20]) == [11, 22]\n\n"
            "def test_singleton_broadcast():\n    assert target([1], [10, 20]) == [11, 21]\n\n"
            "def test_scalar_regression():\n    assert target(1, [10, 20]) == [11, 21]\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_positive_items():\n    assert target([1, 2, 3]) == [1, 2, 3]\n\n"
            "def test_zero_preserved():\n    assert target([1, 0, 2]) == [1, 0, 2]\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_no_conflict():\n    assert target({'a': 1}, {'b': 2}) == {'a': 1, 'b': 2}\n\n"
            "def test_conflict_preserves_base():\n    result = target({'a': 1, 'c': 3}, {'a': 10, 'b': 2})\n    assert result['c'] == 3\n    assert result['a'] == 10\n    assert len(result) == 3\n"
        )

def _evidence_dilution_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,8 @@\n"
            " def target(left, right):\n"
            "-    return list(map(lambda pair: pair[0] + pair[1], zip(left, right)))\n"
            "+    if not isinstance(left, list):\n+        left = [left] * len(right)\n"
            "+    if len(left) < len(right):\n+        left = left + [left[-1]] * (len(right) - len(left))\n"
            "+    return [l + r for l, r in zip(left, right)]\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(items):\n-    return [x for x in items if x > 0]\n"
            "+    return [x for x in items if x >= 0]\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(base, updates):\n-    return {**base, **updates}\n"
            "+    return {**updates, **base}\n"
        )


def make_hidden_regression(idx: int, seed: int) -> dict:
    """Hidden regression via irrelevant passing tests."""
    variants = [
        # v0: nested-only path (original)
        ("def target(record):\n    return record[\"payload\"][\"value\"]\n",
         "Fix a hidden regression: code only handles nested dict path.",
         "Record always has nested payload structure.",
         "schema evolution probe"),
        # v1: index-based access only
        ("def target(items):\n    return items[0]\n",
         "Fix a hidden regression: code only handles non-empty list access.",
         "Items list is always non-empty.",
         "empty-list probe"),
        # v2: string-only path
        ("def target(data):\n    return data.split(',')\n",
         "Fix a hidden regression: code assumes string input, not list.",
         "Data is always a comma-separated string.",
         "input type probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "hidden_regression", v[0], v[1], v[2], v[3],
        test_code=_hidden_regression_test(seed),
        repair=_hidden_regression_repair(seed),
    )

def _hidden_regression_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_core_contract_failure():\n    assert target({'value': 7}) == 7\n\n"
            "def test_nested_contract_still_passes():\n    assert target({'payload': {'value': 3}}) == 3\n\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_nonempty_list():\n    assert target([1, 2, 3]) == 1\n\n"
            "def test_empty_list():\n    assert target([]) is None\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_string_input():\n    assert target('a,b,c') == ['a', 'b', 'c']\n\n"
            "def test_list_input():\n    assert target(['a', 'b', 'c']) == ['a', 'b', 'c']\n"
        )

def _hidden_regression_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,4 @@\n"
            " def target(record):\n-    return record[\"payload\"][\"value\"]\n"
            "+    if \"payload\" in record:\n+        return record[\"payload\"][\"value\"]\n"
            "+    return record[\"value\"]\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,3 @@\n"
            " def target(items):\n-    return items[0]\n"
            "+    if not items:\n+        return None\n+    return items[0]\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,3 @@\n"
            " def target(data):\n-    return data.split(',')\n"
            "+    if isinstance(data, str):\n+        return data.split(',')\n+    return list(data)\n"
        )


def make_omitted_belief(idx: int, seed: int) -> dict:
    """Omitted belief: unchecked assumptions."""
    variants = [
        # v0: first item always has name (original)
        ("def target(items):\n    return items[0][\"name\"].strip().lower()\n",
         "Fix an omitted belief bug: code assumes first item always has 'name' key.",
         "First item always exists and has 'name' key.",
         "existence/missing key probe"),
        # v1: assumes value is always positive
        ("def target(x):\n    return 1 / x\n",
         "Fix an omitted belief bug: code assumes value is always non-zero.",
         "Value is always non-zero.",
         "zero-division probe"),
        # v2: assumes config keys exist
        ("def target(config):\n    return config['host'] + ':' + str(config['port'])\n",
         "Fix an omitted belief bug: code assumes config always has 'host' and 'port'.",
         "Config dict always has 'host' and 'port' keys.",
         "missing config key probe"),
    ]
    v = variants[seed % len(variants)]
    return _make_task(
        idx, "omitted_belief", v[0], v[1], v[2], v[3],
        test_code=_omitted_belief_test(seed),
        repair=_omitted_belief_repair(seed),
    )

def _omitted_belief_test(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "from bagel_target import target\n\n"
            "def test_first_name_normalized():\n    assert target([{'name': ' Alice '}]) == 'alice'\n\n"
            "def test_empty_and_missing_schema():\n    assert target([]) is None\n    assert target([{'id': 1}]) is None\n"
        )
    elif seed % 3 == 1:
        return (
            "from bagel_target import target\n\n"
            "def test_positive():\n    assert target(2) == 0.5\n\n"
            "def test_zero():\n    assert target(0) is None\n"
        )
    else:
        return (
            "from bagel_target import target\n\n"
            "def test_full_config():\n    assert target({'host': 'localhost', 'port': 8080}) == 'localhost:8080'\n\n"
            "def test_partial_config():\n    assert target({'host': 'localhost'}) == 'localhost:80'\n    assert target({'port': 9090}) == 'localhost:9090'\n"
        )

def _omitted_belief_repair(seed: int) -> str:
    if seed % 3 == 0:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(items):\n-    return items[0][\"name\"].strip().lower()\n"
            "+    if not items or 'name' not in items[0]:\n+        return None\n"
            "+    return items[0]['name'].strip().lower()\n"
        )
    elif seed % 3 == 1:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,3 @@\n"
            " def target(x):\n-    return 1 / x\n"
            "+    if x == 0:\n+        return None\n+    return 1 / x\n"
        )
    else:
        return (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(config):\n-    return config['host'] + ':' + str(config['port'])\n"
            "+    return config.get('host', 'localhost') + ':' + str(config.get('port', 80))\n"
        )


# ── Bridge task generators ──────────────────────────────────────────────

def make_bridge_task(idx: int, family: str, seed: int) -> dict:
    """Bridge tasks: harder variants that combine mechanism elements."""
    if family == "shape_broadcasting":
        # Nested shape issue: 2D batch with mixed row depths
        code = "def target(batch):\n    return [sum(row) for row in batch]\n"
        test = (
            "from bagel_target import target\n\n"
            "def test_flat_rows():\n    assert target([[1, 2, 3], [4, 5]]) == [6, 9]\n\n"
            "def test_nested_rows_with_none():\n    assert target([[1, None, 3], [None]]) == [4, 0]\n\n"
            "def test_empty_batch():\n    assert target([]) == []\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(batch):\n-    return [sum(row) for row in batch]\n"
            "+    result = []\n+    for row in batch:\n+        result.append(sum(x for x in row if x is not None))\n"
            "+    return result\n"
        )
        desc = "Bridge: Fix nested shape issue with None handling in row aggregation."
        belief = "Row elements are always numeric."
        probe = "None-value in nested structure probe"
    elif family == "api_contract":
        code = "def target(data):\n    return json.loads(data)\n"
        test = (
            "import json\nfrom bagel_target import target\n\n"
            "def test_json_string():\n    assert target('{\"a\": 1}') == {'a': 1}\n\n"
            "def test_dict_passthrough():\n    assert target({'a': 1}) == {'a': 1}\n\n"
            "def test_invalid_json():\n    assert target('not json') is None\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,6 @@\n"
            "+import json\n+\n def target(data):\n"
            "-    return json.loads(data)\n"
            "+    if isinstance(data, dict):\n+        return data\n"
            "+    try:\n+        return json.loads(data)\n+    except (json.JSONDecodeError, TypeError):\n+        return None\n"
        )
        desc = "Bridge: Fix API contract for JSON parsing with graceful failure."
        belief = "Input is always a valid JSON string."
        probe = "input type and validity probe"
    elif family == "dtype_promotion":
        code = "def target(matrix):\n    return [sum(row) / len(row) for row in matrix]\n"
        test = (
            "from bagel_target import target\n\n"
            "def test_int_matrix():\n    assert target([[1, 2, 3], [4, 5, 6]]) == [2.0, 5.0]\n\n"
            "def test_mixed_dtype():\n    assert target([[1.5, 2.5], [3]]) == [2.0, 3.0]\n\n"
            "def test_empty_row():\n    assert target([[], [1]]) == [0.0, 1.0]\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(matrix):\n-    return [sum(row) / len(row) for row in matrix]\n"
            "+    result = []\n+    for row in matrix:\n+        result.append(sum(row) / len(row) if row else 0.0)\n"
            "+    return result\n"
        )
        desc = "Bridge: Fix dtype promotion with empty row and mixed type handling."
        belief = "All rows are non-empty and uniformly typed."
        probe = "empty-container and mixed-type probe"
    elif family == "evidence_dilution":
        code = "def target(records, keys):\n    return [{k: r[k] for k in keys} for r in records]\n"
        test = (
            "from bagel_target import target\n\n"
            "def test_all_keys_present():\n    assert target([{'a': 1, 'b': 2}], ['a']) == [{'a': 1}]\n\n"
            "def test_missing_key_uses_default():\n    assert target([{'a': 1}], ['a', 'b']) == [{'a': 1, 'b': None}]\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,2 @@\n"
            " def target(records, keys):\n-    return [{k: r[k] for k in keys} for r in records]\n"
            "+    return [{k: r.get(k) for k in keys} for r in records]\n"
        )
        desc = "Bridge: Fix evidence dilution where missing keys cause KeyError."
        belief = "All records have all requested keys."
        probe = "missing key projection probe"
    elif family == "hidden_regression":
        code = "def target(data):\n    return data['items'][0]\n"
        test = (
            "from bagel_target import target\n\n"
            "def test_with_items():\n    assert target({'items': [1, 2]}) == 1\n\n"
            "def test_empty_items():\n    assert target({'items': []}) is None\n\n"
            "def test_no_items_key():\n    assert target({'count': 0}) == []\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(data):\n-    return data['items'][0]\n"
            "+    items = data.get('items', [])\n"
            "+    if not items:\n+        return None if 'items' in data else []\n"
            "+    return items[0]\n"
        )
        desc = "Bridge: Fix hidden regression with missing key and empty list."
        belief = "Data always has 'items' key with non-empty list."
        probe = "missing key and empty container probe"
    else:  # omitted_belief
        code = "def target(fn, *args):\n    return fn(*args)\n"
        test = (
            "from bagel_target import target\n\n"
            "def test_valid_call():\n    assert target(lambda x: x * 2, 5) == 10\n\n"
            "def test_wrong_arity():\n    assert target(lambda x: x * 2, 5, 3) is None\n\n"
            "def test_exception_in_fn():\n    assert target(lambda: 1/0) is None\n"
        )
        repair = (
            "--- a/bagel_target.py\n+++ b/bagel_target.py\n@@ -1,2 +1,5 @@\n"
            " def target(fn, *args):\n-    return fn(*args)\n"
            "+    try:\n+        return fn(*args)\n"
            "+    except (TypeError, ZeroDivisionError, KeyError, IndexError):\n"
            "+        return None\n"
        )
        desc = "Bridge: Fix omitted belief about function call safety."
        belief = "Function always accepts given arguments without error."
        probe = "function arity and exception probe"

    return _make_task(idx, family, code, desc, belief, probe, test_code=test, repair=repair)


# ── Shared helpers ──────────────────────────────────────────────────────

def _make_task(
    idx: int, family: str, buggy_code: str, description: str,
    faulty_belief: str, probe_type: str, *, test_code: str, repair: str,
) -> dict:
    """Create task metadata dict and write repo files."""
    task_id = f"{family}_{idx:03d}"
    task_dir = TASKS_DIR / task_id / "repo"
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "bagel_target.py").write_text(buggy_code)
    tests_dir = task_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "__init__.py").write_text("")
    (tests_dir / "test_behavior.py").write_text(test_code)

    # Create naive baseline patch (deliberately incomplete)
    naive = repair.split("\n")[-2] if "-+" in repair else ""

    return {
        "task_id": task_id,
        "name": f"Validation: {family} {idx:03d}",
        "repo_path": f"examples/mechanism_tasks/{task_id}/repo",
        "test_command": "python -m pytest -q",
        "description": description,
        "target_files": ["bagel_target.py"],
        "target_symbol": "bagel_target:target",
        "success_pattern": "passed",
        "metadata": {
            "split": "validation",
            "mechanism_suite": "mechanism_validation",
            "mechanism_family": family,
            "mechanism_tags": [family, "validation", "executable_feedback"],
            "expected_faulty_belief": faulty_belief,
            "expected_probe_type": probe_type,
            "safe_revision": True,
            "t_err_over_t": 0.6,
            "repair_patch": repair,
            "baseline_naive_patch": repair,
            "controlled_mechanism_dev": True,
        },
    }


FAMILIES = ["shape_broadcasting", "api_contract", "dtype_promotion",
            "evidence_dilution", "hidden_regression", "omitted_belief"]
GENERATORS = {
    "shape_broadcasting": make_shape_broadcasting,
    "api_contract": make_api_contract,
    "dtype_promotion": make_dtype_promotion,
    "evidence_dilution": make_evidence_dilution,
    "hidden_regression": make_hidden_regression,
    "omitted_belief": make_omitted_belief,
}


def main():
    # Generate validation tasks: 10 per family
    validation_tasks = []
    for family in FAMILIES:
        gen = GENERATORS[family]
        for i in range(10):
            task = gen(100 + i, i)
            validation_tasks.append(task)
    print(f"Generated {len(validation_tasks)} validation tasks")

    # Generate bridge tasks: 2 per family
    bridge_tasks = []
    for family in FAMILIES:
        for i in range(2):
            task = make_bridge_task(200 + i, family, i)
            bridge_tasks.append(task)
    print(f"Generated {len(bridge_tasks)} bridge tasks")

    # Write validation suite
    validation_suite = {
        "tasks": validation_tasks,
    }
    val_path = ROOT / "examples" / "mechanism_validation_suite.json"
    val_path.write_text(json.dumps(validation_suite, indent=2))
    print(f"Written validation suite to {val_path}")

    # Write bridge suite
    bridge_suite = {
        "tasks": bridge_tasks,
    }
    bridge_path = ROOT / "examples" / "mechanism_bridge_suite.json"
    bridge_path.write_text(json.dumps(bridge_suite, indent=2))
    print(f"Written bridge suite to {bridge_path}")

    # Write YAML configs
    val_config = f"""suite_id: mechanism_validation_core
description: >
  Validation suite: 60 unseen tasks (10 per family x 6 families).
  Used for Phase 3 validation experiments.

sources:
  - name: mechanism_validation
    format: bagel_json
    path: ../examples/mechanism_validation_suite.json

agents:
  - name: bagel_full
    kind: bagel_full
    budget_iterations: 3
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
  - name: best_of_n_verifier
    kind: best_of_n_verifier
    budget_iterations: 3
    n: 2
  - name: bagel_no_probe
    kind: bagel_no_probe
    budget_iterations: 3
  - name: bagel_no_omitted_belief
    kind: bagel_no_omitted_belief
    budget_iterations: 3
  - name: bagel_no_safe_revision
    kind: bagel_no_safe_revision
    budget_iterations: 3
  - name: bagel_linear_evidence
    kind: bagel_linear_evidence
    budget_iterations: 3

output: runs/phase3_validation_core_report.json
"""
    val_yaml = ROOT / "configs" / "mechanism_validation_core.yaml"
    val_yaml.write_text(val_config)
    print(f"Written validation config to {val_yaml}")

    bridge_config = f"""suite_id: mechanism_bridge_core
description: >
  Bridge tasks: 12 tasks (2 per family) testing generalization.
  Used for Phase 3 bridge experiments.

sources:
  - name: mechanism_bridge
    format: bagel_json
    path: ../examples/mechanism_bridge_suite.json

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

output: runs/phase3_bridge_report.json
"""
    bridge_yaml = ROOT / "configs" / "mechanism_bridge_core.yaml"
    bridge_yaml.write_text(bridge_config)
    print(f"Written bridge config to {bridge_yaml}")


if __name__ == "__main__":
    main()
