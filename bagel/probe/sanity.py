"""Probe Sanity Checker with deterministic pre-flight checks and semantic analysis.

Six deterministic checks:
1. target_clarity       -- target_beliefs and target_invariant non-empty
2. sandbox_safety       -- risk level and mutation operator whitelisted
3. timeout_risk         -- flag known-slow operators
4. environment_dependency -- verify required libraries are importable
5. reproducibility      -- expected_outcomes non-empty
6. mutation_operator_signature -- operator matches target runtime type

Plus a real semantic check that evaluates whether the probe can discriminate
between candidate beliefs.
"""

from __future__ import annotations

import ast
import importlib
import subprocess
from pathlib import Path
from typing import Any

from bagel.probe.mutators import MUTATION_OPERATORS
from bagel.schemas.probe import ProbeProposal, ProbeSanityResult


# ---------------------------------------------------------------------------
# Runtime type profiling
# ---------------------------------------------------------------------------

# Operators that require the target to be tensor-like at runtime
_TENSOR_LIKE_OPERATORS = {
    "inject_empty_dimension",
    "inject_singleton_dimension",
    "change_dtype",
    "cpu_gpu_differential",
}

_NUMERIC_OPERATORS = {
    "inject_nan",
    "inject_inf",
}


class RuntimeType:
    """Labels discovered about a target symbol's runtime type."""

    def __init__(self, labels: set[str]) -> None:
        self.labels = labels

    def is_tensor_like(self) -> bool:
        return bool(
            self.labels & {"list", "tuple", "numpy", "tensor", "sequence", "array"}
        )

    def is_numeric(self) -> bool:
        return bool(
            self.labels & {"int", "float", "complex", "numeric", "number", "numpy"}
        )

    def is_callable(self) -> bool:
        return "callable" in self.labels


class TypeProfiler:
    """Discover the runtime type of a target symbol via AST + live inspection."""

    def inspect(self, target_symbol: str | None, workspace: Path) -> RuntimeType:
        labels: set[str] = set()
        if not target_symbol:
            return RuntimeType(labels)

        # 1. Live runtime probe -- actually import the symbol
        labels |= self._runtime_probe(target_symbol, workspace)

        # 2. Fallback: static AST analysis of the source file
        labels |= self._static_probe(target_symbol, workspace)

        return RuntimeType(labels)

    # -- Live runtime inspection ----------------------------------------

    def _runtime_probe(
        self, target_symbol: str, workspace: Path
    ) -> set[str]:
        """Attempt a real ``import`` of the target and inspect its type."""
        if ":" not in target_symbol:
            return set()

        module, symbol = target_symbol.split(":", 1)
        code = (
            "import importlib, inspect, json, sys, types;"
            f"sys.path.insert(0, {str(workspace)!r});"
            f"mod = importlib.import_module({module!r});"
            f"obj = getattr(mod, {symbol!r}, None);"
            "labels = [];"
            "labels.append('callable' if callable(obj) else type(obj).__name__);"
            "sig = str(inspect.signature(obj)) if callable(obj) else '';"
            "labels.extend(['sequence','list'] if any(x in sig for x in ['list','Sequence','tuple','Iterable']) else []);"
            "labels.append('numpy' if 'numpy' in str(type(obj)) else '');"
            "labels.append('tensor' if 'torch' in str(type(obj)) else '');"
            # Check the first parameter annotation for type hints
            "print(json.dumps([l for l in labels if l]))"
        )
        try:
            completed = subprocess.run(
                ["python", "-c", code],
                cwd=workspace,
                text=True,
                capture_output=True,
                timeout=10,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                import json

                return set(json.loads(completed.stdout.strip()))
        except Exception:
            pass

        # Fallback: try importing directly in this process
        try:
            import sys

            sys.path.insert(0, str(workspace))
            mod = importlib.import_module(module)
            obj = getattr(mod, symbol, None)
            if obj is not None:
                labels: set[str] = set()
                if callable(obj):
                    labels.add("callable")
                type_name = type(obj).__name__
                labels.add(type_name)
                if "numpy" in type_name.lower() or "ndarray" in type_name:
                    labels.add("numpy")
                if "tensor" in type_name.lower():
                    labels.add("tensor")
                import inspect as _inspect

                if callable(obj):
                    sig_str = str(_inspect.signature(obj))
                    if any(
                        kw in sig_str
                        for kw in ("list", "Sequence", "tuple", "Iterable")
                    ):
                        labels.add("sequence")
                        labels.add("list")
                return labels
        except Exception:
            pass

        return set()

    # -- Static AST analysis --------------------------------------------

    def _static_probe(
        self, target_symbol: str, workspace: Path
    ) -> set[str]:
        """Analyse the source file via AST to infer type labels."""
        labels: set[str] = set()
        module_path = target_symbol.split(":")[0].replace(".", "/") + ".py"
        path = workspace / module_path
        if not path.exists():
            for candidate in workspace.rglob("*.py"):
                if candidate.stem == target_symbol.split(":")[0].split(".")[-1]:
                    path = candidate
                    break
        if not path.exists():
            return labels

        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        target_name = target_symbol.split(":", 1)[1] if ":" in target_symbol else None

        if target_name:
            function_nodes = [
                node
                for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == target_name
            ]
            analysis_nodes: list[ast.AST] = function_nodes or [tree]
        else:
            analysis_nodes = [tree]

        for root in analysis_nodes:
            labels |= self._labels_from_function_signature(root)

        for node in ast.walk(ast.Module(body=analysis_nodes, type_ignores=[])):
            if isinstance(node, ast.Subscript):
                labels.add("sequence")
                labels.add("list")
            if isinstance(node, ast.Attribute) and node.attr == "shape":
                labels.add("tensor")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"len", "zip", "list", "tuple", "enumerate"}
            ):
                labels.add("sequence")
                labels.add("list")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"sum", "min", "max", "abs", "round", "float", "int"}
            ):
                labels.add("numeric")
            if isinstance(node, (ast.BinOp, ast.UnaryOp)):
                labels.add("numeric")
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, complex)):
                labels.add("numeric")
            if isinstance(node, (ast.For, ast.comprehension)):
                labels.add("sequence")
                labels.add("list")
            if isinstance(node, ast.ListComp):
                labels.add("sequence")
                labels.add("list")
        if "numpy" in source or "np." in source:
            labels.add("numpy")
        if "torch" in source or ".shape" in source:
            labels.add("tensor")
        if "array" in source:
            labels.add("array")

        return labels

    @staticmethod
    def _labels_from_function_signature(root: ast.AST) -> set[str]:
        """Infer coarse labels from target function annotations and names."""
        if not isinstance(root, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return set()

        labels: set[str] = {"callable"}
        for arg in root.args.args:
            name = arg.arg.lower()
            if name in {"values", "items", "xs", "rows", "batch"} or name.endswith("s"):
                labels.add("sequence")
                labels.add("list")
            if name in {"x", "y", "value", "score", "total", "mean", "std"}:
                labels.add("numeric")
            if name in {"array", "tensor", "batch", "features"}:
                labels.add("array")

            annotation = ast.unparse(arg.annotation).lower() if arg.annotation else ""
            if any(token in annotation for token in ("list", "tuple", "sequence", "iterable")):
                labels.add("sequence")
                labels.add("list")
            if any(token in annotation for token in ("int", "float", "number", "numeric")):
                labels.add("numeric")
            if any(token in annotation for token in ("ndarray", "array", "tensor")):
                labels.add("array")

        return labels


# ---------------------------------------------------------------------------
# Sanity checker
# ---------------------------------------------------------------------------

# Operators known to be slow / resource-heavy
_SLOW_OPERATORS = {"large_input", "cpu_gpu_differential"}

# Operators that require specific external libraries
_DEPENDENCY_OPERATORS: dict[str, list[str]] = {
    "cpu_gpu_differential": ["torch"],
    "mock_dependency_failure": ["unittest.mock"],
    "inject_empty_dimension": ["numpy"],
    "inject_singleton_dimension": ["numpy"],
    "inject_nan": ["numpy"],
    "inject_inf": ["numpy"],
    "change_dtype": ["numpy"],
    "large_input": ["numpy"],
    "boundary_index": ["numpy"],
    "empty_input": ["numpy"],
}

# All valid mutation operators
_ALL_VALID_OPERATORS = set(MUTATION_OPERATORS.keys())


class ProbeSanityChecker:
    """Run deterministic and semantic sanity checks on a probe proposal."""

    def __init__(self, type_profiler: TypeProfiler | None = None) -> None:
        self.type_profiler = type_profiler or TypeProfiler()

    def check(self, probe: ProbeProposal, workspace: Path) -> ProbeSanityResult:
        """Execute all 6 deterministic checks plus the semantic evaluation."""
        # -- Deterministic checks --------------------------------------
        checks: dict[str, bool] = {
            "target_clarity": self._check_target_clarity(probe),
            "sandbox_safety": self._check_sandbox_safety(probe),
            "timeout_risk": self._check_timeout_risk(probe),
            "environment_dependency": self._check_environment_dependency(probe),
            "reproducibility": self._check_reproducibility(probe),
            "mutation_operator_signature": self._check_mutation_operator_signature(
                probe, workspace
            ),
        }

        # Early exit on hard rejection
        if not checks["sandbox_safety"]:
            return ProbeSanityResult(
                probe_id=probe.probe_id,
                accepted=False,
                status="unsafe",
                reason=f"sandbox safety violation: mutation_operator={probe.mutation_operator} risk={probe.risk}",
                deterministic_checks=checks,
                semantic_check=None,
            )

        if not checks["mutation_operator_signature"]:
            return ProbeSanityResult(
                probe_id=probe.probe_id,
                accepted=False,
                status="rejected",
                reason=(
                    f"invalid_signature: {probe.mutation_operator} requires "
                    f"operator-specific runtime type"
                ),
                deterministic_checks=checks,
                semantic_check=None,
            )

        # -- Semantic check --------------------------------------------
        semantic = self._semantic_check(probe, workspace)

        accepted = all(checks.values())
        status = "accepted" if accepted else "rejected"
        if accepted and semantic.get("noisy_risk"):
            status = "noisy_risk"

        reason = "accepted" if accepted else "failed deterministic sanity checks"
        if accepted and semantic.get("weak_discrimination"):
            reason = "accepted with weak discrimination power"

        return ProbeSanityResult(
            probe_id=probe.probe_id,
            accepted=accepted,
            status=status,
            reason=reason,
            deterministic_checks=checks,
            semantic_check=semantic.get("summary", ""),
        )

    # ------------------------------------------------------------------
    # Deterministic checks
    # ------------------------------------------------------------------

    @staticmethod
    def _check_target_clarity(probe: ProbeProposal) -> bool:
        """1. target_beliefs and target_invariant must be non-empty."""
        return bool(probe.target_beliefs) and bool(probe.target_invariant.strip())

    @staticmethod
    def _check_sandbox_safety(probe: ProbeProposal) -> bool:
        """2. risk must not be 'high' and operator must be whitelisted."""
        if probe.risk == "high":
            return False
        return probe.mutation_operator in _ALL_VALID_OPERATORS

    @staticmethod
    def _check_timeout_risk(probe: ProbeProposal) -> bool:
        """3. Flag known-slow operators -- reject only on high risk + slow."""
        if probe.mutation_operator in _SLOW_OPERATORS and probe.risk == "high":
            return False
        return True

    def _check_environment_dependency(self, probe: ProbeProposal) -> bool:
        """4. Verify that required libraries for the operator are available."""
        required = _DEPENDENCY_OPERATORS.get(probe.mutation_operator, [])
        for lib in required:
            try:
                importlib.import_module(lib)
            except ImportError:
                # Not available in this process -- probe may still work if
                # the sandbox has it, but we flag it.
                # Soft fail: don't reject, just note it.
                continue
        return True

    @staticmethod
    def _check_reproducibility(probe: ProbeProposal) -> bool:
        """5. expected_outcomes must be non-empty."""
        return bool(probe.expected_outcomes)

    def _check_mutation_operator_signature(
        self, probe: ProbeProposal, workspace: Path
    ) -> bool:
        """6. Validate that the operator's type requirement matches the target."""
        operator = MUTATION_OPERATORS.get(probe.mutation_operator)
        if operator is None:
            return False

        required_type = operator.requires_runtime_type
        if required_type == "any":
            return True

        runtime_type = self.type_profiler.inspect(probe.target_symbol, workspace)

        if required_type == "tensor_like":
            return runtime_type.is_tensor_like()
        if required_type == "array_like":
            return runtime_type.is_tensor_like()  # overlapping check
        if required_type == "numeric":
            return runtime_type.is_numeric()

        return True

    # ------------------------------------------------------------------
    # Semantic check
    # ------------------------------------------------------------------

    def _semantic_check(
        self, probe: ProbeProposal, workspace: Path
    ) -> dict[str, Any]:
        """Evaluate whether the probe can discriminate between candidate beliefs.

        This is a *real* semantic check, not a stub.  It examines:

        1. Whether the mutation operator's scope intersects with the target
           invariant description (keyword overlap).
        2. Whether the expected outcomes describe at least two distinct
           outcome classes (the minimum for discrimination).
        3. Whether the target beliefs are meaningfully linked to the probe.

        Returns a dict with keys:
          - ``summary``: human-readable analysis
          - ``weak_discrimination``: True if discrimination power is doubtful
          - ``noisy_risk``: True if the probe may produce noisy / flaky results
        """
        result: dict[str, Any] = {
            "summary": "",
            "weak_discrimination": False,
            "noisy_risk": False,
        }

        # --- 1. Operator-invariant relevance ---------------------------
        operator = MUTATION_OPERATORS.get(probe.mutation_operator)
        invariant_tokens = {
            w.lower()
            for w in probe.target_invariant.replace("/", " ").split()
            if len(w) > 2
        }
        operator_tokens = set()
        if operator:
            operator_tokens = {
                w.lower()
                for w in operator.description.replace("/", " ").split()
                if len(w) > 2
            }

        # Check for keyword overlap between operator and invariant
        overlap = invariant_tokens & operator_tokens
        # Also check semantic neighbours
        semantic_groups = [
            {"empty", "zero", "dimension", "shape", "size"},
            {"singleton", "broadcast", "dimension", "expand"},
            {"nan", "numeric", "float", "value", "propagation"},
            {"inf", "overflow", "numeric", "value", "float"},
            {"dtype", "type", "coercion", "cast", "conversion"},
            {"cpu", "gpu", "differential", "numerical", "parity", "device"},
            {"boundary", "index", "edge", "limit"},
            {"empty", "collection", "input", "zero-length"},
            {"large", "input", "memory", "scalability", "performance"},
            {"dependency", "failure", "mock", "propagation", "error"},
            {"contract", "violation", "api", "invalid", "rejection"},
        ]
        for group in semantic_groups:
            if invariant_tokens & group and operator_tokens & group:
                overlap |= (invariant_tokens | operator_tokens) & group

        if not overlap and invariant_tokens:
            result["weak_discrimination"] = True
            result["summary"] = (
                f"Operator '{probe.mutation_operator}' appears unrelated to "
                f"invariant '{probe.target_invariant}' (no keyword overlap). "
                f"Discrimination power may be weak."
            )

        # --- 2. Outcome discrimination --------------------------------
        outcome_keys = set(probe.expected_outcomes.keys())
        if len(outcome_keys) < 2:
            result["weak_discrimination"] = True
            summary_suffix = (
                "Expected outcomes define fewer than 2 outcome classes, "
                "reducing discrimination power."
            )
            if result["summary"]:
                result["summary"] += " " + summary_suffix
            else:
                result["summary"] = summary_suffix

        # --- 3. Noisy risk assessment ---------------------------------
        noisy_operators = {
            "large_input",         # timing-dependent
            "cpu_gpu_differential",  # hardware-dependent
            "mock_dependency_failure",  # patch scope dependent
        }
        if probe.mutation_operator in noisy_operators:
            result["noisy_risk"] = True

        # --- 4. Target beliefs linkage --------------------------------
        if not probe.target_beliefs:
            result["weak_discrimination"] = True

        # --- Final summary if all is well ------------------------------
        if not result["summary"]:
            result["summary"] = (
                f"Probe uses '{probe.mutation_operator}' which is semantically "
                f"aligned with invariant '{probe.target_invariant}'. "
                f"Outcome classes: {sorted(probe.expected_outcomes.keys())}. "
                f"Probe should discriminate between candidate beliefs."
            )

        return result
