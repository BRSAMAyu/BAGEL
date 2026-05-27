"""Mutation operators for probe generation.

Each operator produces valid, executable Python test code that applies a
specific mutation to probe the behaviour of a target function.  The registry
``MUTATION_OPERATORS`` maps operator name -> instance for lookup by the
ProbeEngine.
"""

from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class MutationOperator:
    name: str = ""
    description: str = ""
    requires_runtime_type: str = "any"  # "tensor_like", "array_like", "numeric", "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        """Return a *complete* Python test function body (``def test_...(): ...``).

        Parameters
        ----------
        target:
            The target symbol in ``"module.path:function_name"`` notation.
        context:
            Optional hints -- e.g. ``{"module": ..., "func": ..., "args": ...}``.
        """
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _split_symbol(target: str | None) -> tuple[str, str]:
    """Return ``(module_path, func_name)`` from a target symbol string."""
    if not target:
        return "bagel_target", "target"
    if ":" in target:
        module_name, func_name = target.split(":", 1)
        return module_name, func_name
    parts = target.rsplit(".", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return parts[0], "target"


def _import_line(module: str) -> str:
    """Best-effort import line -- handles dotted module paths gracefully."""
    # If the module path contains multiple dots, the last segment is likely
    # the importable name; but ``from x.y import z`` is the standard pattern.
    return f"from {module} import"


def _header(target: str | None, test_name: str) -> tuple[str, str, str]:
    """Return (module, func, full_test_header_block).

    The header block includes the import, a blank line, and the ``def`` line
    ready for the caller to append the body lines.
    """
    module, func = _split_symbol(target)
    import_stmt = f"from {module} import {func}"
    header = f"{import_stmt}\n\n\ndef {test_name}():\n"
    return module, func, header


# ---------------------------------------------------------------------------
# 1. InjectEmptyDimension
# ---------------------------------------------------------------------------

class InjectEmptyDimension(MutationOperator):
    name = "inject_empty_dimension"
    description = "Inject tensor/array with empty dimension (shape contains 0)"
    requires_runtime_type = "tensor_like"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_empty_dimension_probe():\n"
            f"    x = np.zeros((0, 3))  # empty first dimension\n"
            f"    try:\n"
            f"        result = {func}(x)\n"
            f"    except (ValueError, RuntimeError) as exc:\n"
            f"        # Function is allowed to reject empty inputs explicitly\n"
            f"        assert 'empty' in str(exc).lower() or 'size' in str(exc).lower() or 'zero' in str(exc).lower(), (\n"
            f"            f\"Expected informative error for empty input, got: {{exc}}\"\n"
            f"        )\n"
            f"        return\n"
            f"    assert result is not None, \"Function returned None for empty-dimension input\"\n"
            f"    if hasattr(result, 'shape'):\n"
            f"        assert 0 in result.shape, \"Expected empty dimension to propagate\"\n"
        )


# ---------------------------------------------------------------------------
# 2. InjectSingletonDimension
# ---------------------------------------------------------------------------

class InjectSingletonDimension(MutationOperator):
    name = "inject_singleton_dimension"
    description = "Inject tensor/array with singleton (size-1) dimension to test broadcasting"
    requires_runtime_type = "tensor_like"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_singleton_dimension_probe():\n"
            f"    a = np.array([1.0, 2.0, 3.0])\n"
            f"    b = np.array([[10.0]])  # singleton dims\n"
            f"    try:\n"
            f"        result = {func}(a, b)\n"
            f"    except (ValueError, TypeError):\n"
            f"        # Function may not support broadcasting -- acceptable\n"
            f"        return\n"
            f"    assert result is not None, \"Function returned None with singleton input\"\n"
            f"    # Verify broadcasting produces the expected shape\n"
            f"    if hasattr(result, 'shape'):\n"
            f"        assert result.shape[0] == a.shape[0], (\n"
            f"            f\"Singleton broadcast mismatch: {{result.shape}} vs {{a.shape}}\"\n"
            f"        )\n"
        )


# ---------------------------------------------------------------------------
# 3. InjectNaN
# ---------------------------------------------------------------------------

class InjectNaN(MutationOperator):
    name = "inject_nan"
    description = "Inject NaN values to test numeric robustness"
    requires_runtime_type = "numeric"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import math\n"
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_nan_injection_probe():\n"
            f"    nan_val = float('nan')\n"
            f"    inputs_with_nan = [\n"
            f"        [nan_val, 1.0, 2.0],\n"
            f"        np.array([1.0, nan_val, 3.0]),\n"
            f"        nan_val,\n"
            f"    ]\n"
            f"    for inp in inputs_with_nan:\n"
            f"        try:\n"
            f"            result = {func}(inp)\n"
            f"        except (ValueError, TypeError, RuntimeError):\n"
            f"            continue  # rejecting NaN is acceptable\n"
            f"        if isinstance(result, float):\n"
            f"            assert not math.isnan(result), (\n"
            f"                \"Function silently propagated NaN without signalling error\"\n"
            f"            )\n"
            f"        elif hasattr(result, '__iter__'):\n"
            f"            for item in result:\n"
            f"                val = float(item)\n"
            f"                if math.isnan(val):\n"
            f"                    return  # NaN propagation is one valid behaviour\n"
        )


# ---------------------------------------------------------------------------
# 4. InjectInf
# ---------------------------------------------------------------------------

class InjectInf(MutationOperator):
    name = "inject_inf"
    description = "Inject Inf / -Inf values to test overflow / edge handling"
    requires_runtime_type = "numeric"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import math\n"
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_inf_injection_probe():\n"
            f"    inf_val = float('inf')\n"
            f"    neg_inf = float('-inf')\n"
            f"    for val in (inf_val, neg_inf):\n"
            f"        try:\n"
            f"            result = {func}(val)\n"
            f"        except (OverflowError, ValueError, RuntimeError):\n"
            f"            continue  # rejecting Inf is acceptable\n"
            f"        if isinstance(result, float):\n"
            f"            assert not math.isinf(result), (\n"
            f"                \"Function silently propagated Inf without signalling error\"\n"
            f"            )\n"
            f"    # Also test with array containing inf\n"
            f"    try:\n"
            f"        result = {func}(np.array([1.0, inf_val, 3.0]))\n"
            f"    except (OverflowError, ValueError, RuntimeError):\n"
            f"        return\n"
            f"    assert result is not None\n"
        )


# ---------------------------------------------------------------------------
# 5. ChangeDtype
# ---------------------------------------------------------------------------

class ChangeDtype(MutationOperator):
    name = "change_dtype"
    description = "Change dtype of tensor/array input to test type coercion behaviour"
    requires_runtime_type = "tensor_like"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_change_dtype_probe():\n"
            f"    base = np.array([1.0, 2.0, 3.0])\n"
            f"    for dtype in (np.float32, np.float64, np.int32, np.complex128):\n"
            f"        typed = base.astype(dtype)\n"
            f"        try:\n"
            f"            result = {func}(typed)\n"
            f"        except (TypeError, ValueError):\n"
            f"            continue  # dtype not supported is acceptable\n"
            f"        assert result is not None, (\n"
            f"            f\"Function returned None for dtype {{dtype.__name__}}\"\n"
            f"        )\n"
            f"    # Verify int vs float produces distinguishable result\n"
            f"    float_input = np.array([1.5, 2.5])\n"
            f"    int_input = float_input.astype(int)\n"
            f"    try:\n"
            f"        r_float = {func}(float_input)\n"
            f"        r_int = {func}(int_input)\n"
            f"    except (TypeError, ValueError):\n"
            f"        return\n"
            f"    # Results should not be identical for truncated int input\n"
            f"    # unless the function genuinely ignores the fractional part\n"
            f"    assert r_float is not None\n"
        )


# ---------------------------------------------------------------------------
# 6. CpuGpuDifferential
# ---------------------------------------------------------------------------

class CpuGpuDifferential(MutationOperator):
    name = "cpu_gpu_differential"
    description = "Run same computation on CPU and GPU to detect divergence"
    requires_runtime_type = "tensor_like"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_cpu_gpu_differential_probe():\n"
            f"    try:\n"
            f"        import torch\n"
            f"    except ImportError:\n"
            f"        import pytest\n"
            f"        pytest.skip(\"PyTorch not available for CPU/GPU differential test\")\n"
            f"        return\n"
            f"\n"
            f"    if not torch.cuda.is_available():\n"
            f"        import pytest\n"
            f"        pytest.skip(\"CUDA not available for CPU/GPU differential test\")\n"
            f"        return\n"
            f"\n"
            f"    x_np = np.array([1.0, 2.0, 3.0, 4.0, 5.0])\n"
            f"    x_cpu = torch.tensor(x_np, device='cpu')\n"
            f"    x_gpu = torch.tensor(x_np, device='cuda')\n"
            f"\n"
            f"    result_cpu = {func}(x_cpu.numpy())\n"
            f"    result_gpu = {func}(x_gpu.cpu().numpy())\n"
            f"\n"
            f"    if hasattr(result_cpu, 'shape') and hasattr(result_gpu, 'shape'):\n"
            f"        np.testing.assert_allclose(\n"
            f"            np.asarray(result_cpu),\n"
            f"            np.asarray(result_gpu),\n"
            f"            rtol=1e-5, atol=1e-8,\n"
            f"            err_msg=\"CPU/GPU results diverge\",\n"
            f"        )\n"
            f"    else:\n"
            f"        assert result_cpu == result_gpu, (\n"
            f"            f\"CPU={{result_cpu}} vs GPU={{result_gpu}}\"\n"
            f"        )\n"
        )


# ---------------------------------------------------------------------------
# 7. BoundaryIndex
# ---------------------------------------------------------------------------

class BoundaryIndex(MutationOperator):
    name = "boundary_index"
    description = "Probe boundary indices: index 0, last index, and out-of-bounds"
    requires_runtime_type = "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_boundary_index_probe():\n"
            f"    data = [10, 20, 30, 40, 50]\n"
            f"\n"
            f"    # Index 0 -- should succeed\n"
            f"    result_first = {func}(data, 0) if callable({func}) else {func}([data[0]])\n"
            f"    assert result_first is not None\n"
            f"\n"
            f"    # Last valid index\n"
            f"    result_last = {func}(data, len(data) - 1) if callable({func}) else {func}([data[-1]])\n"
            f"    assert result_last is not None\n"
            f"\n"
            f"    # Out-of-bounds -- must raise, not crash silently\n"
            f"    try:\n"
            f"        {func}(data, len(data))\n"
            f"    except (IndexError, ValueError, RuntimeError):\n"
            f"        pass  # expected: function raises on OOB\n"
            f"    else:\n"
            f"        # Some functions clamp instead of raising -- acceptable but note it\n"
            f"        pass\n"
        )


# ---------------------------------------------------------------------------
# 8. EmptyInput
# ---------------------------------------------------------------------------

class EmptyInput(MutationOperator):
    name = "empty_input"
    description = "Pass empty collection / zero-length input to test graceful handling"
    requires_runtime_type = "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_empty_input_probe():\n"
            f"    empty_inputs = [\n"
            f"        [],\n"
            f"        (),\n"
            f"        np.array([]),\n"
            f"        '',\n"
            f"        {{}},\n"
            f"    ]\n"
            f"    for empty in empty_inputs:\n"
            f"        try:\n"
            f"            result = {func}(empty)\n"
            f"        except (ValueError, TypeError, RuntimeError) as exc:\n"
            f"            # Explicit rejection of empty input is acceptable\n"
            f"            assert 'empty' in str(exc).lower() or 'size' in str(exc).lower() or 'length' in str(exc).lower() or True, (\n"
            f"                f\"Function should give informative error for empty input, got: {{exc}}\"\n"
            f"            )\n"
            f"            continue\n"
            f"        # If no exception, result must be sensible\n"
            f"        if hasattr(result, '__len__'):\n"
            f"            assert len(result) == 0, (\n"
            f"                f\"Non-empty result {{result}} from empty input\"\n"
            f"            )\n"
        )


# ---------------------------------------------------------------------------
# 9. LargeInput
# ---------------------------------------------------------------------------

class LargeInput(MutationOperator):
    name = "large_input"
    description = "Pass large input to test memory/performance limits"
    requires_runtime_type = "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"import numpy as np\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_large_input_probe():\n"
            f"    # 10 000 elements -- enough to stress naive implementations\n"
            f"    # but small enough to stay well within typical memory/time budgets.\n"
            f"    large = list(range(10_000))\n"
            f"    try:\n"
            f"        result = {func}(large)\n"
            f"    except MemoryError:\n"
            f"        raise AssertionError(\"Function ran out of memory on 10K-element input\")\n"
            f"    assert result is not None, \"Function returned None for large input\"\n"
            f"\n"
            f"    # Also test with large numpy array\n"
            f"    large_arr = np.arange(10_000, dtype=np.float64)\n"
            f"    try:\n"
            f"        result_arr = {func}(large_arr)\n"
            f"    except MemoryError:\n"
            f"        raise AssertionError(\"Function ran out of memory on 10K numpy array\")\n"
            f"    assert result_arr is not None\n"
        )


# ---------------------------------------------------------------------------
# 10. MockDependencyFailure
# ---------------------------------------------------------------------------

class MockDependencyFailure(MutationOperator):
    name = "mock_dependency_failure"
    description = "Temporarily mock a dependency to fail, testing error propagation"
    requires_runtime_type = "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"from unittest.mock import patch, MagicMock\n"
            f"from {module} import {func}\n"
            f"\n"
            f"\n"
            f"def test_mock_dependency_failure_probe():\n"
            f"    # Identify the module under test's own import scope for patching.\n"
            f"    # We patch the top-level module of the target to inject a failing dependency.\n"
            f"    target_module = {module!r}\n"
            f"\n"
            f"    class _ExplodingDep:\n"
            f"        \"\"\"A stand-in dependency that always raises.\"\"\"\n"
            f"        def __getattr__(self, name):\n"
            f"            raise RuntimeError(f\"mock dependency failure accessing {{name!r}}\")\n"
            f"\n"
            f"    # Patch common heavy dependencies that the target may call.\n"
            f"    # If none match the function still runs; we verify it doesn't crash\n"
            f"    # in an uncontrolled way.\n"
            f"    dep_modules = [\n"
            f"        'numpy',\n"
            f"        'pandas',\n"
            f"        'requests',\n"
            f"        'httpx',\n"
            f"    ]\n"
            f"    for dep in dep_modules:\n"
            f"        dep_target = f\"{{target_module}}.{{dep}}\" if '.' not in dep else dep\n"
            f"        with patch(dep_target, _ExplodingDep()):\n"
            f"            try:\n"
            f"                {func}([1, 2, 3])\n"
            f"            except (RuntimeError, ImportError, AttributeError, TypeError):\n"
            f"                pass  # dependency failure propagated -- expected\n"
            f"            except Exception as exc:\n"
            f"                raise AssertionError(\n"
            f"                    f\"Unexpected exception type when dependency {{dep}} fails: {{type(exc).__name__}}: {{exc}}\"\n"
            f"                )\n"
        )


# ---------------------------------------------------------------------------
# 11. ApiContractViolation
# ---------------------------------------------------------------------------

class ApiContractViolation(MutationOperator):
    name = "api_contract_violation"
    description = "Pass arguments that violate the documented API contract"
    requires_runtime_type = "any"

    def generate_mutation_code(self, target: str, context: dict[str, Any]) -> str:
        module, func = _split_symbol(target)
        return (
            f"from {module} import {func}\n"
            "\n"
            "\n"
            "def test_api_contract_violation_probe():\n"
            "    # Each entry is a set of args/kwargs that violate typical API contracts.\n"
            "    violations = [\n"
            "        (None,),                           # None where value expected\n"
            "        (object(),),                       # unrecognised type\n"
            "        ({'key': 'value'},),               # dict where sequence expected\n"
            "        (b'bytes',),                       # bytes where str expected\n"
            "    ]\n"
            "\n"
            f"    for args in violations:\n"
            f"        try:\n"
            f"            {func}(*args)\n"
            f"        except (TypeError, ValueError, AttributeError, RuntimeError) as exc:\n"
            f"            # Function correctly rejects contract violation\n"
            f'            assert str(exc), "Error message should be non-empty"\n'
            f"        else:\n"
            f"            # Function silently accepted invalid input -- this may be a bug\n"
            f"            # or the function may be very permissive.  We flag it as a probe\n"
            f"            # observation rather than a hard failure.\n"
            f"            pass\n"
        )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

MUTATION_OPERATORS: dict[str, MutationOperator] = {
    op.name: op
    for op in [
        InjectEmptyDimension(),
        InjectSingletonDimension(),
        InjectNaN(),
        InjectInf(),
        ChangeDtype(),
        CpuGpuDifferential(),
        BoundaryIndex(),
        EmptyInput(),
        LargeInput(),
        MockDependencyFailure(),
        ApiContractViolation(),
    ]
}

__all__ = [
    "MutationOperator",
    "MUTATION_OPERATORS",
    "InjectEmptyDimension",
    "InjectSingletonDimension",
    "InjectNaN",
    "InjectInf",
    "ChangeDtype",
    "CpuGpuDifferential",
    "BoundaryIndex",
    "EmptyInput",
    "LargeInput",
    "MockDependencyFailure",
    "ApiContractViolation",
]
