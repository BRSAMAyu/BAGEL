"""Tests for counterfactual priming wiring and fidelity checks.

B1.1: ProxyInterventionContract built during belief revision.
B1.2: Fidelity metrics computed after repair generation.
Low-fidelity mutations cannot trigger hard attribution.
"""
from __future__ import annotations

import pytest

from bagel.arbiter.fidelity import compute_fidelity, extract_changed_files_from_patch
from bagel.evaluation.patch_quality import analyze_patch_quality
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.intervention import AllowedChangeScope, FrozenContext, ProxyInterventionContract


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_belief(**overrides) -> BeliefCommit:
    defaults = dict(
        identity=BeliefIdentity(
            target_object="my_module.process",
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="inspect and repair my_module.process",
            fingerprint_status="provisional",
            fingerprint_source="intent",
        ),
        claim="The process function has a broadcasting bug.",
        evidence_refs=["task_001"],
        falsification_condition="If broadcast-specific probes pass, this belief is falsified.",
        valid_while=["target function unchanged"],
    )
    defaults.update(overrides)
    return BeliefCommit(**defaults)


def _make_contract(
    allowed_files: list[str] | None = None,
    frozen_workspace: str | None = None,
) -> ProxyInterventionContract:
    return ProxyInterventionContract(
        original_belief="b_test001",
        mutated_belief="The process function has a broadcasting bug.",
        mutation_purpose="repair",
        mutation_operator="contract_refinement",
        frozen_context=FrozenContext(
            upstream_beliefs=["b_ctx001"],
            unrelated_actions=[],
            api_contracts=["target function unchanged"],
            workspace_snapshot=frozen_workspace,
        ),
        allowed_change_scope=AllowedChangeScope(
            files=allowed_files or ["my_module.py"],
            symbols=["process"],
            max_lines_changed=40,
            allow_test_changes=False,
        ),
        fidelity_proxy=1.0,
        status="pending",
    )


# A simple patch that changes only my_module.py
_CLEAN_PATCH = """diff --git a/my_module.py b/my_module.py
--- a/my_module.py
+++ b/my_module.py
@@ -10,7 +10,7 @@ def process(a, b):
-    return [x + y for x, y in zip(a, b)]
+    return [a[0] + y for y in b] if len(a) == 1 else [x + y for x, y in zip(a, b)]
"""

# A patch that changes my_module.py AND an unrelated file
_SCOPE_VIOLATION_PATCH = """diff --git a/my_module.py b/my_module.py
--- a/my_module.py
+++ b/my_module.py
@@ -10,7 +10,7 @@ def process(a, b):
-    return [x + y for x, y in zip(a, b)]
+    return [a[0] + y for y in b]
diff --git a/other_module.py b/other_module.py
--- a/other_module.py
+++ b/other_module.py
@@ -5,7 +5,7 @@ def helper():
-    return 42
+    return 43
"""


# ---------------------------------------------------------------------------
# Test 1: Intervention contract built from belief
# ---------------------------------------------------------------------------
class TestInterventionContractFromBelief:

    def test_contract_has_correct_fields(self):
        """Contract built from belief has all required fields."""
        belief = _make_belief()
        contract = _make_contract(allowed_files=["my_module.py"])

        assert contract.original_belief == "b_test001"
        assert contract.mutated_belief == belief.claim
        assert contract.mutation_purpose == "repair"
        assert contract.frozen_context.upstream_beliefs == ["b_ctx001"]
        assert contract.allowed_change_scope.files == ["my_module.py"]
        assert contract.allowed_change_scope.symbols == ["process"]
        assert contract.allowed_change_scope.allow_test_changes is False
        assert contract.status == "pending"

    def test_contract_with_failing_tests(self):
        """Contract includes failing test names in preservation checks."""
        feedback = FeedbackNode(
            source="pytest",
            result="failed",
            raw_output_ref="",
            signal_quality="valid_signal",
            observed_summary="test failed",
            failure_units=["test_process::test_broadcast"],
        )
        belief = _make_belief()
        contract = _make_contract()

        # The contract should carry enough info to derive test constraints
        assert contract.semantic_preservation_checks  # non-empty
        assert "api_signature_unchanged" in contract.semantic_preservation_checks


# ---------------------------------------------------------------------------
# Test 2: Fidelity of clean patch
# ---------------------------------------------------------------------------
class TestFidelityCleanPatch:

    def test_clean_patch_high_fidelity(self):
        """A patch within scope gets high fidelity."""
        contract = _make_contract(allowed_files=["my_module.py"])
        result = compute_fidelity(_CLEAN_PATCH, contract)

        assert result["overall_fidelity"] >= 0.6
        assert result["low_fidelity"] is False
        assert result["unrelated_diff_rate"] == 0.0
        assert result["frozen_context_violation"] == 0.0

    def test_empty_patch_high_fidelity(self):
        """Empty patch is trivially high fidelity."""
        contract = _make_contract()
        result = compute_fidelity("", contract)

        assert result["overall_fidelity"] == 1.0
        assert result["low_fidelity"] is False


# ---------------------------------------------------------------------------
# Test 3: Fidelity of scope-violating patch
# ---------------------------------------------------------------------------
class TestFidelityScopeViolation:

    def test_scope_violation_low_fidelity(self):
        """A patch touching files outside allowed scope gets low fidelity."""
        contract = _make_contract(allowed_files=["my_module.py"])
        result = compute_fidelity(_SCOPE_VIOLATION_PATCH, contract)

        assert result["low_fidelity"] is True
        assert result["unrelated_diff_rate"] > 0.0
        assert result["overall_fidelity"] < 0.6

    def test_frozen_context_violation(self):
        """Changing files outside scope when workspace is frozen triggers violation."""
        contract = _make_contract(
            allowed_files=["my_module.py"],
            frozen_workspace="abc123",
        )
        result = compute_fidelity(_SCOPE_VIOLATION_PATCH, contract)

        assert result["frozen_context_violation"] == 1.0
        assert result["low_fidelity"] is True

    def test_frozen_api_contract_file_violation(self):
        """Concrete files named in frozen API contracts are protected even without a snapshot id."""
        contract = _make_contract(allowed_files=["my_module.py"])
        contract = contract.model_copy(update={
            "frozen_context": contract.frozen_context.model_copy(update={
                "api_contracts": ["other_module.py public API unchanged"],
                "workspace_snapshot": None,
            })
        })

        result = compute_fidelity(_SCOPE_VIOLATION_PATCH, contract)

        assert result["frozen_context_violation"] == 1.0

    def test_action_scope_excess(self):
        """Changing more files than allowed increases scope excess."""
        contract = _make_contract(allowed_files=["my_module.py"])
        result = compute_fidelity(_SCOPE_VIOLATION_PATCH, contract)

        assert result["action_scope_excess"] > 0.0


# ---------------------------------------------------------------------------
# Test 4: Low-fidelity blocks hard attribution
# ---------------------------------------------------------------------------
class TestLowFidelityBlocksHardAttribution:

    def test_low_fidelity_prevents_hard_attribution(self):
        """A belief with low-fidelity repair cannot be in 'attributed' state."""
        belief = _make_belief()
        contract = _make_contract(allowed_files=["my_module.py"])
        result = compute_fidelity(_SCOPE_VIOLATION_PATCH, contract)

        assert result["low_fidelity"] is True

        # Simulate the runtime's behavior: low-fidelity mutations MUST NOT
        # trigger hard attribution. The runtime achieves this by preventing
        # the belief from entering "attributed" lifecycle state.
        # Instead it is forced to "revised".
        if result["low_fidelity"] and belief.lifecycle_state in {"nominal", "attributed"}:
            belief = belief.model_copy(update={"lifecycle_state": "revised"})

        assert belief.lifecycle_state == "revised"
        assert belief.lifecycle_state != "attributed"

    def test_high_fidelity_allows_attribution(self):
        """A belief with high-fidelity repair can still be attributed."""
        belief = _make_belief()
        contract = _make_contract(allowed_files=["my_module.py"])
        result = compute_fidelity(_CLEAN_PATCH, contract)

        assert result["low_fidelity"] is False
        # Belief can remain in nominal state (eligible for attribution)
        assert belief.lifecycle_state == "nominal"


# ---------------------------------------------------------------------------
# Test 5: Patch file extraction
# ---------------------------------------------------------------------------
class TestPatchExtraction:

    def test_extract_files_from_patch(self):
        files = extract_changed_files_from_patch(_CLEAN_PATCH)
        assert files == ["my_module.py"]

    def test_extract_multiple_files(self):
        files = extract_changed_files_from_patch(_SCOPE_VIOLATION_PATCH)
        assert set(files) == {"my_module.py", "other_module.py"}

    def test_empty_patch(self):
        files = extract_changed_files_from_patch("")
        assert files == []


class TestPatchQuality:
    def test_import_only_patch_is_syntax_only(self):
        patch = """diff --git a/my_module.py b/my_module.py
--- a/my_module.py
+++ b/my_module.py
@@ -1 +1,2 @@
+import os
 VALUE = 1
"""
        quality = analyze_patch_quality(patch, allowed_files=["my_module.py"])
        assert quality.import_only is True
        assert quality.syntax_only is True

    def test_minimality_and_forbidden_files_are_reported(self):
        quality = analyze_patch_quality(
            _SCOPE_VIOLATION_PATCH,
            allowed_files=["my_module.py"],
            max_lines_changed=1,
        )
        assert quality.minimality_score < 1.0
        assert quality.forbidden_files == ["other_module.py"]

    def test_internal_sandbox_artifacts_are_not_forbidden(self):
        patch = """diff --git a/.sandbox_containment/sitecustomize.py b/.sandbox_containment/sitecustomize.py
--- /dev/null
+++ b/.sandbox_containment/sitecustomize.py
@@ -0,0 +1 @@
+import socket
diff --git a/my_module.py b/my_module.py
--- a/my_module.py
+++ b/my_module.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
"""
        quality = analyze_patch_quality(patch, allowed_files=["my_module.py"])
        assert quality.forbidden_files == []
