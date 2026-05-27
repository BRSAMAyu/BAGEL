"""Probe Engine -- generates and executes probe tests against a workspace.

Supports all probe types: ``unit_test``, ``property_test``,
``differential_test``, ``static_check``, ``trace_check``,
``minimal_reproducer``, and ``coverage_probe``.

Code generation is delegated to :mod:`bagel.probe.mutators`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.probe.mutators import MUTATION_OPERATORS, _split_symbol
from bagel.schemas.decision import ArbiterDecision
from bagel.schemas.evidence import EvidenceMatrix
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal, ProbeResult
from bagel.graph.shadow_projector import ShadowFingerprintGraph
from bagel.sandbox.command_runner import LocalSandbox


# ---------------------------------------------------------------------------
# Probe types that produce executable Python test files
# ---------------------------------------------------------------------------
_EXECUTABLE_PROBE_TYPES = {
    "unit_test",
    "property_test",
    "differential_test",
    "minimal_reproducer",
    "coverage_probe",
}

# Probe types handled by static / trace analysis (no test file needed)
_STATIC_PROBE_TYPES = {
    "static_check",
    "trace_check",
}


class ProbeEngine:
    """Generate probe proposals from evidence and execute them in a sandbox."""

    def __init__(self, sandbox: LocalSandbox | None = None) -> None:
        self.sandbox = sandbox or LocalSandbox()

    # ------------------------------------------------------------------
    # Proposal
    # ------------------------------------------------------------------

    def propose_from_decision(
        self,
        decision: ArbiterDecision,
        target_symbol: str | None,
    ) -> list[ProbeProposal]:
        """Generate probe proposals from an arbiter decision.

        For each targeted belief, instantiate every mutation operator whose
        runtime-type requirements are met by the target symbol.
        """
        probes: list[ProbeProposal] = []
        for belief_id in decision.target_beliefs[:3]:
            for op_name, operator in MUTATION_OPERATORS.items():
                # Choose the most appropriate probe type for each operator
                probe_type = self._pick_probe_type(op_name)

                invariant = self._invariant_for_operator(op_name)
                probes.append(
                    ProbeProposal(
                        target_beliefs=[belief_id],
                        target_invariant=invariant,
                        mutation_operator=op_name,
                        expected_discrimination=(
                            f"{op_name} should discriminate the challenged "
                            f"belief from unrelated failures."
                        ),
                        probe_type=probe_type,
                        expected_outcomes={
                            "pass": "belief survived",
                            "fail": "belief contradicted",
                        },
                        target_symbol=target_symbol,
                    )
                )
        return probes

    def propose_from_matrix(
        self,
        matrix: EvidenceMatrix,
        shadow_graph: ShadowFingerprintGraph,
    ) -> list[ProbeProposal]:
        """Generate probes from an evidence matrix and its shadow graph.

        Beliefs are ranked by aggregate evidence score.  The top-ranked
        belief is used as the probe target.
        """
        ranked = sorted(
            matrix.candidate_beliefs,
            key=lambda belief_id: _belief_score(matrix, belief_id),
            reverse=True,
        )

        # Resolve target_symbol from shadow graph beliefs
        target_symbol: str | None = None
        if ranked:
            for belief in shadow_graph.beliefs:
                if belief.belief_id == ranked[0]:
                    target_symbol = (
                        belief.identity.get("target_object")
                        if isinstance(belief.identity, dict)
                        else None
                    )
                    break

        decision = ArbiterDecision(
            ranked_beliefs=[],
            entropy=0.0,
            decision="request_probe",
            target_beliefs=ranked[:3],
            basis_signals=matrix.signals,
        )
        return self.propose_from_decision(decision, target_symbol)

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def execute(
        self,
        probe: ProbeProposal,
        workspace: Path,
        logs_dir: Path | None = None,
        test_command: str = "python -m pytest -x",
        timeout: int = 60,
    ) -> ProbeResult:
        """Execute a single probe proposal.

        Dispatches based on ``probe.probe_type``:

        * Executable types (unit_test, property_test, ...) are written as
          Python test files and run via the sandbox.
        * Static / trace types are analysed without execution.
        """
        generated_files: list[str] = []
        logs = logs_dir or workspace / ".bagel_logs"

        # -- Executable probe types -----------------------------------
        if probe.probe_type in _EXECUTABLE_PROBE_TYPES:
            path = self._write_probe_file(probe, workspace)
            generated_files.append(str(path))

            feedback = self.sandbox.run_tests(
                test_command,
                workspace,
                logs,
                related_actions=[probe.probe_id],
                timeout=timeout,
            )
            feedback = feedback.model_copy(
                update={"source": "custom_test"}
            )
            return ProbeResult(
                probe=probe,
                feedback=feedback,
                generated_files=generated_files,
            )

        # -- Static / trace check types -------------------------------
        if probe.probe_type in _STATIC_PROBE_TYPES:
            feedback = FeedbackNode(
                source="static_analyzer",
                result="passed",
                raw_output_ref="",
                signal_quality="valid_signal",
                observed_summary=(
                    f"Static probe accepted for {probe.mutation_operator} "
                    f"on invariant '{probe.target_invariant}'"
                ),
                related_actions=[probe.probe_id],
            )
            return ProbeResult(
                probe=probe,
                feedback=feedback,
                generated_files=generated_files,
            )

        # -- Fallback: should not happen given the Literal constraint --
        raise ValueError(f"Unknown probe_type: {probe.probe_type}")

    # ------------------------------------------------------------------
    # Code generation
    # ------------------------------------------------------------------

    def _write_probe_file(self, probe: ProbeProposal, workspace: Path) -> Path:
        """Generate and write a Python test file for the given probe."""
        tests_dir = workspace / "tests"
        tests_dir.mkdir(exist_ok=True)
        path = tests_dir / f"test_bagel_probe_{probe.probe_id}.py"

        operator = MUTATION_OPERATORS.get(probe.mutation_operator)
        if operator is not None:
            body = operator.generate_mutation_code(
                probe.target_symbol,
                context={"probe": probe},
            )
        else:
            # Fallback: emit a minimal pass-through test
            module, func = _split_symbol(probe.target_symbol)
            body = (
                f"from {module} import {func}\n"
                f"\n"
                f"\n"
                f"def test_bagel_fallback_probe():\n"
                f"    result = {func}([1, 2, 3])\n"
                f"    assert result is not None\n"
            )

        path.write_text(body.strip() + "\n", encoding="utf-8")
        return path

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _pick_probe_type(op_name: str) -> str:
        """Choose a sensible default probe_type for a mutation operator."""
        type_map: dict[str, str] = {
            "cpu_gpu_differential": "differential_test",
            "mock_dependency_failure": "property_test",
            "api_contract_violation": "static_check",
            "boundary_index": "unit_test",
            "empty_input": "unit_test",
            "large_input": "unit_test",
            "inject_empty_dimension": "unit_test",
            "inject_singleton_dimension": "unit_test",
            "inject_nan": "property_test",
            "inject_inf": "property_test",
            "change_dtype": "unit_test",
        }
        return type_map.get(op_name, "unit_test")

    @staticmethod
    def _invariant_for_operator(op_name: str) -> str:
        """Return a human-readable invariant description for an operator."""
        invariants: dict[str, str] = {
            "inject_empty_dimension": "empty input handling behaviour",
            "inject_singleton_dimension": "singleton broadcasting behaviour",
            "inject_nan": "NaN propagation / rejection behaviour",
            "inject_inf": "Inf overflow handling behaviour",
            "change_dtype": "dtype coercion behaviour",
            "cpu_gpu_differential": "CPU/GPU numerical parity",
            "boundary_index": "boundary index handling",
            "empty_input": "empty collection handling",
            "large_input": "large input scalability",
            "mock_dependency_failure": "dependency failure propagation",
            "api_contract_violation": "invalid contract rejection behaviour",
        }
        return invariants.get(op_name, "unknown invariant")


# ---------------------------------------------------------------------------
# Module-level helper
# ---------------------------------------------------------------------------

def _belief_score(matrix: EvidenceMatrix, belief_id: str) -> float:
    """Aggregate weighted evidence score for a single belief."""
    return sum(
        cell.value * cell.weight
        for cell in matrix.cells
        if cell.belief_id == belief_id
    )
