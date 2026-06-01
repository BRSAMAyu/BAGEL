from __future__ import annotations

import json
import time
from copy import deepcopy
from pathlib import Path
from typing import Any

from bagel.config.loader import BagelConfig
from bagel.models.gateway import ModelGateway, ChatMessage, ModelResponse
from bagel.repo.workspace import Workspace, WorkspaceManager
from bagel.sandbox.command_runner import LocalSandbox
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


def _restore_run_workspace(sandbox: LocalSandbox, workspace_root: Path) -> None:
    """Reset an isolated benchmark run workspace between candidate attempts."""
    sandbox.run_command("git restore .", workspace_root, timeout=30)


# ---------------------------------------------------------------------------
# Prompt templates for genuinely distinct baseline behaviors
# ---------------------------------------------------------------------------

_REACT_SYSTEM_PROMPT = """\
You are a ReAct-style coding agent. You solve coding tasks using a
Thought -> Action -> Observation loop. Each turn you MUST:
1. Think: Analyze the current state and plan your next step (natural language).
2. Act: Either propose a code edit patch or run a command.
3. Observe: Receive test output or command results.

You do NOT use structured belief schemas, evidence matrices, or probe engines.
Rely on your reasoning and the test output to iterate.
Always output JSON with keys: thought, action_type (code_edit|run_command), content.
For code_edit, content must be a unified diff patch.
For run_command, content must be the shell command to execute.
"""

_REACT_USER_TEMPLATE = """\
Task: {task_description}
Target files: {target_files}
Test command: {test_command}

Current files content:
{file_contents}

Previous observations:
{observations}

Produce your next Thought-Action step as JSON.
"""

_REFLEXION_SYSTEM_PROMPT = """\
You are a Reflexion-style coding agent. You solve coding tasks by attempting,
reflecting on failures, and retrying with accumulated reflections.

When you fail, you MUST generate a reflection explaining what went wrong and
what to try differently. These reflections are injected into your next attempt.

You do NOT use structured belief schemas, evidence matrices, or probe engines.
Rely on natural language reasoning and accumulated reflections.

Output JSON with keys:
- action_type: "code_edit" or "run_command"
- content: unified diff patch (for code_edit) or shell command (for run_command)
- reflection: (only on failure) what went wrong and what to try differently, max 200 tokens
"""

_REFLEXION_USER_TEMPLATE = """\
Task: {task_description}
Target files: {target_files}
Test command: {test_command}

Current files content:
{file_contents}

Accumulated reflections from previous attempts:
{reflections}

Last test output:
{last_test_output}

Produce your next attempt as JSON.
"""

_CODER_SYSTEM_PROMPT = """\
You are the Coder agent in a fixed multi-agent setup. You write code patches
to solve the given task. You do NOT use structured belief schemas or probe engines.

Output JSON with keys:
- patch: a unified diff patch to apply
- explanation: brief explanation of the change
"""

_CODER_USER_TEMPLATE = """\
Task: {task_description}
Target files: {target_files}
Test command: {test_command}

Current files content:
{file_contents}

{reviewer_feedback}

Produce a code patch as JSON.
"""

_REVIEWER_SYSTEM_PROMPT = """\
You are the Reviewer agent in a fixed multi-agent setup. You review code patches
proposed by the Coder. You do NOT use structured belief schemas or probe engines.

Evaluate the patch for correctness, edge cases, and whether it will pass the tests.

Output JSON with keys:
- approved: true or false
- feedback: detailed feedback for the coder (max 300 tokens), or empty string if approved
"""

_REVIEWER_USER_TEMPLATE = """\
Task: {task_description}
Target files: {target_files}
Test command: {test_command}

Proposed patch:
{patch}

Coder explanation:
{explanation}

Review this patch and respond with JSON.
"""

_MAX_REFLECTION_TOKENS = 200
_MAX_REFLECTIONS = 5

_ORACLE_METADATA_KEYS = frozenset(
    {
        "repair_patch",
        "baseline_naive_patch",
        "best_of_n_candidate_patches",
        "ablation_oracle_denied_for",
        "expected_faulty_belief",
        "expected_faulty_belief_id",
        "expected_probe_type",
        "gold_patch",
        "patch",
        "controlled_mechanism_dev",
    }
)


class BaselineRunner:
    """Runs baseline agents with genuinely distinct behavior."""

    def __init__(self, config: BagelConfig | None = None) -> None:
        self.config = config or BagelConfig()
        self._token_total = 0
        self._token_in_total = 0
        self._token_out_total = 0
        self._cost_total = 0.0

    def _call_model(
        self,
        gateway: ModelGateway,
        executor_config: Any,
        messages: list[ChatMessage],
        schema: type,
    ) -> tuple[Any, ModelResponse | None]:
        """Call model and accumulate token usage into runner-level counters."""
        if not (executor_config and executor_config.enabled):
            return None, None
        try:
            parsed, response = gateway.complete_structured(
                "executor", executor_config, messages, schema
            )
            self._token_in_total += response.token_in
            self._token_out_total += response.token_out
            self._token_total += response.token_in + response.token_out
            self._cost_total += response.cost_usd
            return parsed, response
        except Exception:
            return None, None

    def _flush_token_metrics(self, metrics: dict[str, Any]) -> None:
        """Write accumulated token counters into the metrics dict."""
        metrics["token_cost"] = self._token_total
        metrics["token_in"] = self._token_in_total
        metrics["token_out"] = self._token_out_total
        metrics["model_cost_usd"] = round(self._cost_total, 6)

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        if agent.kind == "bagel_full":
            from bagel.runtime import BagelRuntime
            run_task = task if agent.options.get("expose_oracle_metadata") else self._strip_oracle_metadata(task)
            result = BagelRuntime(self._agent_runtime_config(agent)).run_task(run_task)
            if "baseline_kind" not in result.metrics:
                result.metrics["baseline_kind"] = agent.kind
            if "oracle_metadata_hidden" in run_task.metadata:
                result.metrics["oracle_metadata_hidden"] = True
            return result

        if agent.kind in {"best_of_n", "best_of_n_verifier"}:
            return self._best_of_n(task, agent)

        if agent.kind == "single_pass":
            return self._run_single_pass(task, agent)

        if agent.kind == "react":
            return self._run_react(task, agent)

        if agent.kind == "reflexion":
            return self._run_reflexion(task, agent)

        if agent.kind == "fixed_multi_agent":
            return self._run_fixed_multi_agent(task, agent)

        if agent.kind == "direct_local_retry":
            return self._run_direct_local_retry(task, agent)

        if agent.kind == "codex_like":
            return self._run_codex_like(task, agent)

        if agent.kind == "claude_like":
            return self._run_claude_like(task, agent)

        if agent.kind == "openhands_like":
            return self._run_openhands_like(task, agent)

        # Ablation variants: run BAGEL with flags disabled
        if agent.kind in {
            "bagel_no_fig",
            "bagel_no_probe",
            "bagel_random_probe",
            "bagel_no_safe_revision",
            "bagel_no_precommit",
            "bagel_no_shadow_audit",
            "bagel_no_omitted_audit",
            "bagel_no_omitted_belief",
            "bagel_no_adversarial_probes",
            "bagel_no_heterogeneous_audit",
            "bagel_linear_evidence",
            "bagel_no_counterfactual_priming",
        }:
            return self._run_ablation(task, agent)

        raise ValueError(f"unsupported agent kind: {agent.kind}")

    # ------------------------------------------------------------------
    # Single-pass baseline
    # ------------------------------------------------------------------

    def _run_single_pass(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Single attempt, no retry, no belief pre-commit."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "single_pass"

        is_swebench = bool(self._parse_swebench_list(task.metadata.get("fail_to_pass", [])))
        if is_swebench:
            self._apply_swebench_test_patch(task, workspace, sandbox)

        try:
            file_contents = self._read_target_files(workspace.root, task.target_files)
            patch = self._generate_single_pass_patch(self._baseline_task(task), file_contents, gateway, executor_config, is_swebench=is_swebench)
            metrics["tool_call_count"] += 1

            if not patch:
                self._flush_token_metrics(metrics)
                return self._finalize_result(
                    False, run_id, task, workspace, wm, sandbox, metrics, started, ""
                )

            patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
            metrics["tool_call_count"] += 1

            if patch_result.exit_code != 0:
                self._flush_token_metrics(metrics)
                return self._finalize_result(
                    False, run_id, task, workspace, wm, sandbox, metrics, started, patch
                )

            if is_swebench:
                success, detail = self._evaluate_swebench_patch(task, workspace, sandbox, timeout=self.config.probe.timeout_seconds)
                metrics["swebench_eval_detail"] = detail
            else:
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=self.config.probe.timeout_seconds
                )
                success = feedback.result == "passed"

            if success:
                metrics["first_pass_success_rate"] = 1.0
                metrics["final_success_rate"] = 1.0
                metrics["patch_correctness"] = True
            else:
                metrics["recovery_after_first_failure"] = False
                metrics["final_success_rate"] = 0.0

            self._flush_token_metrics(metrics)
            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, patch
            )
        finally:
            pass

    def _derive_swebench_target_files(self, task: CodingTask) -> list[str]:
        """Return benchmark target files without consulting answer patches.

        Standard SWE-bench rows often include the maintainer patch for scoring
        and diagnostics.  That patch is an oracle answer and must not be used to
        localize files for the agent.  Controlled internal suites can opt into
        this behavior with ``metadata.allow_gold_patch_target_files``; paper
        SWE-bench runs must leave it disabled.
        """
        if not task.metadata.get("allow_gold_patch_target_files", False):
            return task.target_files

        gold_patch = task.metadata.get("gold_patch", "")
        if not gold_patch:
            return task.target_files

        import re
        source_files: list[str] = []
        seen: set[str] = set()
        for line in gold_patch.split("\n"):
            if line.startswith("diff --git a/"):
                parts = line.split("diff --git a/")
                if len(parts) > 1:
                    path = parts[1].split()[0] if parts[1].strip() else ""
                    if path and path not in seen:
                        # Skip test files and sandbox profiles
                        if not path.startswith("tests/") and ".sandbox_profiles" not in path:
                            source_files.append(path)
                            seen.add(path)
        return source_files or task.target_files

    def _generate_single_pass_patch(
        self,
        task: CodingTask,
        file_contents: dict[str, str],
        gateway: ModelGateway,
        executor_config: Any,
        is_swebench: bool = False,
    ) -> str:
        """Generate a single patch via model or deterministic fallback."""
        # Never infer target files from answer patches unless a controlled
        # diagnostic suite explicitly opts into that oracle path.
        target_files = task.target_files
        if is_swebench and not target_files:
            target_files = self._derive_swebench_target_files(task)

        messages = [
            ChatMessage(role="system", content=(
                "You are a coding agent. Produce a unified diff patch to fix the task. "
                "Output ONLY the raw unified diff, starting with 'diff --git'. "
                "Do NOT wrap in markdown. Do NOT add explanations. "
                "IMPORTANT: You MUST modify ONLY the source files listed in 'Target files'. "
                "Do NOT modify test files (files under tests/ directory). "
                "Do NOT modify sandbox profile files (.sandbox_profiles/). "
                "Example format:\n"
                "diff --git a/file.py b/file.py\n--- a/file.py\n+++ b/file.py\n@@ -1,1 +1,1 @@\n-old\n+new"
            )),
            ChatMessage(
                role="user",
                content=f"Task: {task.description}\nTarget files: {target_files}\nTest: {task.test_command}\n\nFiles:\n{json.dumps(file_contents)}"
            ),
        ]
        _, response = self._call_model(gateway, executor_config, messages, str)
        if response is not None:
            from bagel.sandbox.patch_utils import extract_patch, _filter_source_file_diffs
            extracted = extract_patch(response.raw_text)
            raw_patch = extracted.patch or response.raw_text
            # For SWE-bench, filter to keep only source file diffs (no test files)
            if is_swebench and raw_patch:
                raw_patch = _filter_source_file_diffs(raw_patch)
            return raw_patch

        # Deterministic fallback
        from bagel.agents.executor import DeterministicExecutor
        executor = DeterministicExecutor()
        try:
            dummy_belief = BeliefCommit(
                identity=BeliefIdentity(
                    target_object=task.target_symbol or "target",
                    causal_role="bug_localization_hypothesis",
                    supported_action_fingerprint="repair",
                    fingerprint_status="provisional",
                    fingerprint_source="intent",
                ),
                claim="The failure is likely caused by a local implementation invariant.",
                evidence_refs=[task.task_id],
                falsification_condition="Tests pass.",
                valid_while=["target unchanged"],
            )
            action = executor.propose_repair_action(
            self._baseline_task(task), Path(str(task.repo_path)), dummy_belief,
                FeedbackNode(source="pytest", result="failed", raw_output_ref="", signal_quality="valid_signal", observed_summary="initial failure"),
            )
            return action.patch or ""
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # ReAct baseline
    # ------------------------------------------------------------------

    def _run_react(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Thought -> Action -> Observation loop."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "react"

        max_iterations = min(
            agent.options.get("max_iterations", self.config.runtime.max_iterations),
            self.config.runtime.max_iterations,
        )
        observations: list[str] = []
        first_failure = True
        success = False
        final_patch = ""

        try:
            for iteration in range(max_iterations):
                metrics["iterations"] = iteration + 1
                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Think + Act
                action_result = self._react_think_act(
                    task, file_contents, observations, gateway, executor_config
                )
                metrics["tool_call_count"] += 1

                if action_result.get("action_type") == "run_command":
                    # Run a command (e.g., explore the codebase)
                    cmd = action_result.get("content", "")
                    try:
                        cmd_result = sandbox.run_command(
                            cmd, workspace.root, timeout=self.config.probe.timeout_seconds,
                            logs_dir=workspace.sandbox_logs_dir,
                        )
                        observations.append(f"Command '{cmd}': exit={cmd_result.exit_code}, output:\n{cmd_result.stdout[-500:]}\n{cmd_result.stderr[-500:]}")
                    except Exception as exc:
                        observations.append(f"Command '{cmd}' failed: {exc}")
                    metrics["tool_call_count"] += 1
                    continue

                # Code edit: apply patch
                patch = action_result.get("content", "")
                if not patch:
                    observations.append("Agent produced no patch content.")
                    continue

                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1

                if patch_result.exit_code != 0:
                    observations.append(f"Patch apply failed: {patch_result.stderr}")
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False
                    continue

                final_patch = patch

                # Observe: run tests
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir,
                    timeout=self.config.probe.timeout_seconds,
                )
                metrics["tool_call_count"] += 1
                observations.append(f"Test result: {feedback.result}\n{feedback.observed_summary[:500]}")

                if feedback.result == "passed":
                    success = True
                    if iteration == 0:
                        metrics["first_pass_success_rate"] = 1.0
                    else:
                        metrics["recovery_after_first_failure"] = True
                    break
                else:
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False
                    # Revert the patch for a clean slate on the next iteration
                    _restore_run_workspace(sandbox, workspace.root)

            metrics["final_success_rate"] = 1.0 if success else 0.0
            metrics["patch_correctness"] = success
            metrics["wasted_retry_ratio"] = max(0, metrics["iterations"] - (1 if success else 0)) / max(1, metrics["iterations"])
            self._flush_token_metrics(metrics)

            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _react_think_act(
        self,
        task: CodingTask,
        file_contents: dict[str, str],
        observations: list[str],
        gateway: ModelGateway,
        executor_config: Any,
    ) -> dict[str, str]:
        """One ReAct think-act step. Returns dict with action_type and content."""
        obs_text = "\n---\n".join(observations[-5:]) if observations else "(no observations yet)"
        messages = [
            ChatMessage(role="system", content=_REACT_SYSTEM_PROMPT),
            ChatMessage(role="user", content=_REACT_USER_TEMPLATE.format(
                task_description=task.description,
                target_files=", ".join(task.target_files),
                test_command=task.test_command,
                file_contents=json.dumps(file_contents),
                observations=obs_text,
            )),
        ]
        parsed, response = self._call_model(gateway, executor_config, messages, dict)
        if response is not None:
            return parsed

        # Deterministic fallback
        from bagel.agents.executor import DeterministicExecutor
        executor = DeterministicExecutor()
        dummy_belief = BeliefCommit(
            identity=BeliefIdentity(
                target_object=task.target_symbol or "target",
                causal_role="bug_localization_hypothesis",
                supported_action_fingerprint="repair",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            ),
            claim="The failure is likely caused by a local implementation invariant.",
            evidence_refs=[task.task_id],
            falsification_condition="Tests pass.",
            valid_while=["target unchanged"],
        )
        from pathlib import Path as _P
        baseline_task = self._baseline_task(task)
        action = executor.propose_repair_action(
            baseline_task, _P(str(baseline_task.repo_path)), dummy_belief,
            FeedbackNode(source="pytest", result="failed", raw_output_ref="", signal_quality="valid_signal", observed_summary="react fallback"),
        )
        return {"action_type": "code_edit", "content": action.patch or ""}

    # ------------------------------------------------------------------
    # Reflexion baseline
    # ------------------------------------------------------------------

    def _run_reflexion(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Reflection after failure, inject into next attempt."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "reflexion"

        max_iterations = min(
            agent.options.get("max_iterations", self.config.runtime.max_iterations),
            self.config.runtime.max_iterations,
        )
        reflections: list[str] = []
        first_failure = True
        success = False
        final_patch = ""
        last_test_output = ""

        try:
            for iteration in range(max_iterations):
                metrics["iterations"] = iteration + 1
                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Attempt: generate patch
                patch = self._reflexion_attempt(
                    task, file_contents, reflections, last_test_output, gateway, executor_config
                )
                metrics["tool_call_count"] += 1

                if not patch:
                    reflections.append("No patch was generated. Try a different approach.")
                    continue

                # Apply patch
                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1

                if patch_result.exit_code != 0:
                    reflection = self._generate_reflection(
                        task, patch, f"Patch apply failed: {patch_result.stderr}",
                        gateway, executor_config,
                    )
                    if reflection:
                        reflections.append(reflection)
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False
                    continue

                final_patch = patch

                # Run tests
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir,
                    timeout=self.config.probe.timeout_seconds,
                )
                metrics["tool_call_count"] += 1
                last_test_output = f"Test result: {feedback.result}\n{feedback.observed_summary[:500]}"

                if feedback.result == "passed":
                    success = True
                    if iteration == 0:
                        metrics["first_pass_success_rate"] = 1.0
                    else:
                        metrics["recovery_after_first_failure"] = True
                    break
                else:
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False

                    # Generate reflection
                    reflection = self._generate_reflection(
                        task, patch, last_test_output, gateway, executor_config,
                    )
                    if reflection:
                        reflections.append(reflection)
                    # Cap reflections
                    if len(reflections) > _MAX_REFLECTIONS:
                        reflections = reflections[-_MAX_REFLECTIONS:]

                    # Revert for clean slate
                    _restore_run_workspace(sandbox, workspace.root)

            metrics["final_success_rate"] = 1.0 if success else 0.0
            metrics["patch_correctness"] = success
            metrics["wasted_retry_ratio"] = max(0, metrics["iterations"] - (1 if success else 0)) / max(1, metrics["iterations"])
            metrics["reflections_generated"] = len(reflections)
            self._flush_token_metrics(metrics)

            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _reflexion_attempt(
        self,
        task: CodingTask,
        file_contents: dict[str, str],
        reflections: list[str],
        last_test_output: str,
        gateway: ModelGateway,
        executor_config: Any,
    ) -> str:
        """Generate a patch attempt with accumulated reflections."""
        reflections_text = "\n".join(f"- {r}" for r in reflections) if reflections else "(no reflections yet)"
        messages = [
            ChatMessage(role="system", content=_REFLEXION_SYSTEM_PROMPT),
            ChatMessage(role="user", content=_REFLEXION_USER_TEMPLATE.format(
                task_description=task.description,
                target_files=", ".join(task.target_files),
                test_command=task.test_command,
                file_contents=json.dumps(file_contents),
                reflections=reflections_text,
                last_test_output=last_test_output or "(no test output yet)",
            )),
        ]
        parsed, response = self._call_model(gateway, executor_config, messages, dict)
        if response is not None:
            return parsed.get("content", response.raw_text)

        # Deterministic fallback
        from bagel.agents.executor import DeterministicExecutor
        from pathlib import Path as _P
        executor = DeterministicExecutor()
        dummy_belief = BeliefCommit(
            identity=BeliefIdentity(
                target_object=task.target_symbol or "target",
                causal_role="bug_localization_hypothesis",
                supported_action_fingerprint="repair",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            ),
            claim="The failure is likely caused by a local implementation invariant.",
            evidence_refs=[task.task_id],
            falsification_condition="Tests pass.",
            valid_while=["target unchanged"],
        )
        baseline_task = self._baseline_task(task)
        action = executor.propose_repair_action(
            baseline_task, _P(str(baseline_task.repo_path)), dummy_belief,
            FeedbackNode(source="pytest", result="failed", raw_output_ref="", signal_quality="valid_signal", observed_summary="reflexion fallback"),
        )
        return action.patch or ""

    def _generate_reflection(
        self,
        task: CodingTask,
        patch: str,
        test_output: str,
        gateway: ModelGateway,
        executor_config: Any,
    ) -> str | None:
        """Generate a reflection on what went wrong."""
        messages = [
            ChatMessage(
                role="system",
                content="You are reflecting on a failed coding attempt. "
                        "Explain what went wrong and what to try differently. "
                        f"Keep your response under {_MAX_REFLECTION_TOKENS} tokens. "
                        "Output plain text only.",
            ),
            ChatMessage(
                role="user",
                content=f"Task: {task.description}\n\nPatch attempted:\n{patch[:1000]}\n\n"
                        f"Test output:\n{test_output[:1000]}\n\n"
                        "What went wrong and what should be tried differently?",
            ),
        ]
        _, response = self._call_model(gateway, executor_config, messages, str)
        if response is not None:
            return response.raw_text[: _MAX_REFLECTION_TOKENS * 4]
        return "Previous attempt failed. Try a different approach."

    # ------------------------------------------------------------------
    # Fixed multi-agent baseline
    # ------------------------------------------------------------------

    def _run_fixed_multi_agent(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Fixed multi-agent: coder + reviewer."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "fixed_multi_agent"

        max_review_rounds = min(
            agent.options.get("max_review_rounds", 3),
            3,
        )
        first_failure = True
        success = False
        final_patch = ""
        reviewer_feedback_text = ""

        try:
            for review_round in range(max_review_rounds):
                metrics["iterations"] = review_round + 1
                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Coder generates patch
                coder_result = self._coder_step(
                    task, file_contents, reviewer_feedback_text, gateway, executor_config
                )
                metrics["tool_call_count"] += 1

                patch = coder_result.get("patch", "")
                explanation = coder_result.get("explanation", "")

                if not patch:
                    reviewer_feedback_text = "Coder produced no patch. Try again."
                    continue

                # Reviewer reviews patch
                review_result = self._reviewer_step(
                    task, patch, explanation, gateway, executor_config
                )
                metrics["tool_call_count"] += 1

                approved = review_result.get("approved", False)
                feedback = review_result.get("feedback", "")

                if not approved and review_round < max_review_rounds - 1:
                    reviewer_feedback_text = f"Reviewer rejected the patch. Feedback: {feedback}"
                    continue

                # Apply patch (either approved or last round)
                final_patch = patch
                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1

                if patch_result.exit_code != 0:
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False
                    reviewer_feedback_text = f"Patch apply failed: {patch_result.stderr}"
                    # Revert
                    _restore_run_workspace(sandbox, workspace.root)
                    continue

                # Run tests
                test_feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir,
                    timeout=self.config.probe.timeout_seconds,
                )
                metrics["tool_call_count"] += 1

                if test_feedback.result == "passed":
                    success = True
                    if review_round == 0:
                        metrics["first_pass_success_rate"] = 1.0
                    else:
                        metrics["recovery_after_first_failure"] = True
                    break
                else:
                    if first_failure:
                        metrics["had_first_failure"] = True
                        first_failure = False
                    reviewer_feedback_text = f"Tests failed: {test_feedback.observed_summary[:300]}"
                    # Revert for next round
                    _restore_run_workspace(sandbox, workspace.root)

            metrics["final_success_rate"] = 1.0 if success else 0.0
            metrics["patch_correctness"] = success
            metrics["wasted_retry_ratio"] = max(0, metrics["iterations"] - (1 if success else 0)) / max(1, metrics["iterations"])
            metrics["review_rounds"] = metrics.get("iterations", 1)
            self._flush_token_metrics(metrics)

            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _coder_step(
        self,
        task: CodingTask,
        file_contents: dict[str, str],
        reviewer_feedback: str,
        gateway: ModelGateway,
        executor_config: Any,
    ) -> dict[str, str]:
        """Coder agent step: generate a patch."""
        feedback_section = f"\nReviewer feedback:\n{reviewer_feedback}" if reviewer_feedback else ""
        messages = [
            ChatMessage(role="system", content=_CODER_SYSTEM_PROMPT),
            ChatMessage(role="user", content=_CODER_USER_TEMPLATE.format(
                task_description=task.description,
                target_files=", ".join(task.target_files),
                test_command=task.test_command,
                file_contents=json.dumps(file_contents),
                reviewer_feedback=feedback_section,
            )),
        ]
        parsed, response = self._call_model(gateway, executor_config, messages, dict)
        if response is not None:
            return parsed

        # Deterministic fallback
        from bagel.agents.executor import DeterministicExecutor
        from pathlib import Path as _P
        executor = DeterministicExecutor()
        dummy_belief = BeliefCommit(
            identity=BeliefIdentity(
                target_object=task.target_symbol or "target",
                causal_role="bug_localization_hypothesis",
                supported_action_fingerprint="repair",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            ),
            claim="The failure is likely caused by a local implementation invariant.",
            evidence_refs=[task.task_id],
            falsification_condition="Tests pass.",
            valid_while=["target unchanged"],
        )
        baseline_task = self._baseline_task(task)
        action = executor.propose_repair_action(
            baseline_task, _P(str(baseline_task.repo_path)), dummy_belief,
            FeedbackNode(source="pytest", result="failed", raw_output_ref="", signal_quality="valid_signal", observed_summary="coder fallback"),
        )
        return {"patch": action.patch or "", "explanation": "Deterministic fallback patch"}

    def _reviewer_step(
        self,
        task: CodingTask,
        patch: str,
        explanation: str,
        gateway: ModelGateway,
        executor_config: Any,
    ) -> dict[str, Any]:
        """Reviewer agent step: review the proposed patch."""
        messages = [
            ChatMessage(role="system", content=_REVIEWER_SYSTEM_PROMPT),
            ChatMessage(role="user", content=_REVIEWER_USER_TEMPLATE.format(
                task_description=task.description,
                target_files=", ".join(task.target_files),
                test_command=task.test_command,
                patch=patch[:3000],
                explanation=explanation,
            )),
        ]
        parsed, response = self._call_model(gateway, executor_config, messages, dict)
        if response is not None:
            return parsed

        # Deterministic fallback: always approve
        return {"approved": True, "feedback": ""}

    # ------------------------------------------------------------------
    # Best-of-N baseline (unchanged from original)
    # ------------------------------------------------------------------

    def _best_of_n(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        started = time.time()
        candidate_patches = task.metadata.get("best_of_n_candidate_patches")
        if isinstance(candidate_patches, list) and candidate_patches:
            return self._best_of_n_candidate_patches(task, agent, candidate_patches, started)

        from bagel.runtime import BagelRuntime
        best: TaskResult | None = None
        attempts = max(1, agent.n)
        baseline_task = self._baseline_task(task)
        for _ in range(attempts):
            candidate = BagelRuntime(self.config).run_task(baseline_task)
            best = candidate
            if candidate.success:
                break
        assert best is not None
        metrics = dict(best.metrics)
        metrics["best_of_n"] = attempts
        metrics["wasted_retry_ratio"] = max(0, attempts - 1) / attempts
        metrics["wall_clock_time"] = time.time() - started
        metrics["baseline_kind"] = agent.kind
        return best.model_copy(update={"metrics": metrics})

    def _best_of_n_candidate_patches(self, task: CodingTask, agent: AgentConfig, candidate_patches: list[Any], started: float) -> TaskResult:
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id

        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = agent.kind
        attempts = min(max(1, agent.n), len(candidate_patches))
        final_patch = ""
        success = False
        for idx, patch_raw in enumerate(candidate_patches[:attempts]):
            metrics["iterations"] = idx + 1
            patch = str(patch_raw)
            final_patch = patch
            patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
            metrics["tool_call_count"] += 1
            if patch_result.exit_code != 0:
                _restore_run_workspace(sandbox, workspace.root)
                continue
            feedback = sandbox.run_tests(task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=self.config.probe.timeout_seconds)
            metrics["tool_call_count"] += 1
            if feedback.result == "passed":
                success = True
                break
            metrics["had_first_failure"] = True
            _restore_run_workspace(sandbox, workspace.root)
        metrics["best_of_n"] = attempts
        metrics["wasted_retry_ratio"] = max(0, attempts - (1 if success else 0)) / max(1, attempts)
        metrics["recovery_after_first_failure"] = bool(success and metrics.get("had_first_failure"))
        return self._finalize_result(success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch)

    # ------------------------------------------------------------------
    # Ablation variants: run BAGEL runtime with disabled features
    # ------------------------------------------------------------------

    def _run_ablation(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Run BAGEL with specific features disabled for ablation study."""
        from bagel.runtime import BagelRuntime
        if agent.kind == "bagel_no_precommit":
            proxy = agent.model_copy(
                update={
                    "name": f"{agent.name}_direct_retry_control",
                    "kind": "direct_local_retry",
                }
            )
            result = self._run_direct_local_retry(task, proxy)
            adjusted = dict(result.metrics)
            adjusted["baseline_kind"] = agent.kind
            adjusted["ablation_note"] = self._variant_note(agent.kind)
            adjusted["ablation_control_path"] = "direct_local_retry_without_belief_precommit"
            return result.model_copy(update={"metrics": adjusted})

        variant_config = self._variant_config(agent)
        ablation_denied = set(task.metadata.get("ablation_oracle_denied_for", []))
        run_task = self._baseline_task(task) if agent.kind in ablation_denied else task
        result = BagelRuntime(variant_config).run_task(run_task)
        adjusted = dict(result.metrics)
        adjusted["baseline_kind"] = agent.kind
        adjusted["ablation_note"] = self._variant_note(agent.kind)
        if agent.kind in ablation_denied:
            adjusted["controlled_mechanism_oracle_denied"] = True
        return result.model_copy(update={"metrics": adjusted})

    def _variant_config(self, agent: AgentConfig) -> BagelConfig:
        config = self._agent_runtime_config(agent)
        kind = agent.kind
        if kind == "bagel_no_fig":
            config.probe.max_probes_per_failure = 0
            config.probe.max_tiebreaker_probes = 0
            config.static_analysis.shadow_graph_projection = False
            config.static_analysis.extract_necessity_max_new_beliefs = 0
            config.revision.lazy_stale_marking = False
            config.arbiter.entropy_threshold = 999.0
            config.arbiter.tau_conflict = 999.0
        elif kind == "bagel_no_probe":
            config.probe.max_probes_per_failure = 0
            config.probe.max_tiebreaker_probes = 0
        elif kind == "bagel_random_probe":
            config.probe.probe_mode = "random"
        elif kind == "bagel_no_safe_revision":
            config.revision.cascade_risk_threshold = 999.0
            config.revision.lazy_stale_marking = False
        elif kind == "bagel_no_precommit":
            config.runtime.max_iterations = min(config.runtime.max_iterations, 1)
        elif kind == "bagel_no_omitted_audit":
            config.static_analysis.omitted_audit_enabled = False
        elif kind == "bagel_no_omitted_belief":
            config.static_analysis.extract_necessity_max_new_beliefs = 0
        elif kind == "bagel_no_shadow_audit":
            config.static_analysis.shadow_graph_projection = False
        elif kind == "bagel_no_adversarial_probes":
            config.arbiter.entropy_threshold = 999.0
            config.probe.max_tiebreaker_probes = 0
        elif kind == "bagel_no_heterogeneous_audit":
            config.arbiter.entropy_threshold = 999.0
            config.arbiter.tau_conflict = 999.0
        elif kind == "bagel_linear_evidence":
            config.arbiter.alpha_survival = 1.0
            config.arbiter.theta_high = 999.0
        elif kind == "bagel_no_counterfactual_priming":
            if "executor" in config.models:
                config.models["executor"].enabled = False
        return config

    def _agent_runtime_config(self, agent: AgentConfig) -> BagelConfig:
        """Apply per-agent budgets to BAGEL runtime-backed agents.

        Benchmark manifests express the fair iteration budget on AgentConfig.
        BAGELfull used to ignore this and inherit the much larger global
        runtime.max_iterations, which made full BAGEL slower and less fair than
        its controls. Keep the global config as an upper bound and let the
        manifest tighten it per agent.
        """
        config = deepcopy(self.config)
        if agent.budget_iterations:
            config.runtime.max_iterations = min(config.runtime.max_iterations, agent.budget_iterations)
        options = agent.options or {}
        if "max_iterations" in options:
            config.runtime.max_iterations = min(config.runtime.max_iterations, int(options["max_iterations"]))
        if "max_wall_time_minutes" in options:
            config.runtime.max_wall_time_minutes = int(options["max_wall_time_minutes"])
        if "max_repair_tool_calls" in options:
            config.runtime.max_repair_tool_calls = int(options["max_repair_tool_calls"])
        if "tool_loop_timeout_seconds" in options:
            config.runtime.tool_loop_timeout_seconds = int(options["tool_loop_timeout_seconds"])
        if "max_consecutive_no_improve_iterations" in options:
            config.runtime.max_consecutive_no_improve_iterations = int(options["max_consecutive_no_improve_iterations"])
        if "profile" in options and options["profile"] in {"safe_mode", "performance_mode"}:
            config.runtime.profile = options["profile"]
        if config.runtime.profile == "performance_mode":
            config.probe.volatility_reexecutions = min(config.probe.volatility_reexecutions, 1)
            config.probe.max_probes_per_failure = min(config.probe.max_probes_per_failure, 1)
            config.runtime.max_repair_tool_calls = min(config.runtime.max_repair_tool_calls, 3)
            if config.runtime.tool_loop_timeout_seconds is None:
                config.runtime.tool_loop_timeout_seconds = 90
        return config

    def _variant_note(self, kind: str) -> str:
        notes = {
            "bagel_no_fig": "Ablates graph-mediated recovery pressure, shadow projection, omitted-belief admission, and active probes.",
            "bagel_no_probe": "Disables falsification probe execution.",
            "bagel_random_probe": "Bypasses adversarial probe heuristics by running in random order.",
            "bagel_no_safe_revision": "Disables conservative safe-revision stale marking.",
            "bagel_no_precommit": "Uses the same local-retry budget without BAGEL belief precommit or FIG-mediated recovery.",
            "bagel_no_shadow_audit": "Suppresses shadow graph projection and keeps audit strictly local.",
            "bagel_no_omitted_audit": "Disables ExtractNecessity omitted belief candidate admission in auditor.",
            "bagel_no_omitted_belief": "Disables ExtractNecessity omitted belief extraction completely.",
            "bagel_no_adversarial_probes": "Suppresses entropy-triggered adversarial probe path.",
            "bagel_no_heterogeneous_audit": "Suppresses heterogeneous auditor triggers.",
            "bagel_linear_evidence": "Approximates a linear-evidence control by neutralizing asymmetric high-threshold activation.",
            "bagel_no_counterfactual_priming": "Disables model-backed counterfactual priming by falling back to deterministic repair.",
        }
        return notes.get(kind, "")

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    def _reset_token_counters(self) -> None:
        self._token_total = 0
        self._token_in_total = 0
        self._token_out_total = 0
        self._cost_total = 0.0

    @staticmethod
    def _empty_metrics() -> dict[str, Any]:
        return {
            "final_success_rate": 0.0,
            "first_pass_success_rate": 0.0,
            "recovery_after_first_failure": False,
            "had_first_failure": False,
            "cost_to_success": None,
            "wasted_retry_ratio": 0.0,
            "token_cost": 0,
            "token_in": 0,
            "token_out": 0,
            "model_cost_usd": 0.0,
            "tool_call_count": 0,
            "wall_clock_time": 0.0,
            "valid_probe_rate": 0.0,
            "noisy_probe_rate": 0.0,
            "entropy_reduction": 0.0,
            "omitted_belief_precision": None,
            "omitted_belief_recall": None,
            "cascade_failure_rate": 0.0,
            "regression_breakage_rate": 0.0,
            "patch_correctness": False,
            "iterations": 0,
        }

    @staticmethod
    def _read_target_files(workspace_root: Path, target_files: list[str], max_chars: int = 8000) -> dict[str, str]:
        contents: dict[str, str] = {}
        for rel in target_files:
            path = workspace_root / rel
            if path.exists() and path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace")
                contents[rel] = text[:max_chars]
        return contents

    @staticmethod
    def _baseline_task(task: CodingTask) -> CodingTask:
        """Return a baseline-facing task without BAGEL-only repair hints.

        Controlled mechanism Dev tasks may include ``metadata.repair_patch`` to
        drive the BAGEL runtime through a known repair path. Retry/reflection
        baselines must not consume that oracle hint. If the task supplies a
        ``baseline_naive_patch`` it is exposed as the fallback patch instead.
        """
        metadata = dict(task.metadata)
        repair_patch = metadata.pop("repair_patch", None)
        naive_patch = metadata.get("baseline_naive_patch")
        if naive_patch:
            metadata["repair_patch"] = naive_patch
        else:
            metadata.pop("repair_patch", None)
        metadata["bagel_repair_patch_hidden_from_baseline"] = bool(repair_patch)
        return task.model_copy(update={"metadata": metadata})

    @staticmethod
    def _strip_oracle_metadata(task: CodingTask) -> CodingTask:
        """Return a task whose model/runtime cannot consume answer metadata.

        Mechanism-development suites intentionally carry expected beliefs,
        probe labels, oracle repair patches, and naive-control patches for
        controlled internal validation.  Those fields are not legitimate inputs
        for head-to-head agent comparisons, including BAGEL itself.
        """
        metadata = dict(task.metadata)
        removed = sorted(k for k in _ORACLE_METADATA_KEYS if k in metadata)
        for key in removed:
            metadata.pop(key, None)
        if removed:
            metadata["oracle_metadata_hidden"] = removed
        return task.model_copy(update={"metadata": metadata})

    # ------------------------------------------------------------------
    # SWE-bench helpers
    # ------------------------------------------------------------------

    def _parse_swebench_list(self, val) -> list[str]:
        """Parse FAIL_TO_PASS/PASS_TO_PASS from JSONL (JSON string) or already-parsed list."""
        if isinstance(val, list):
            return val
        if isinstance(val, str):
            try:
                parsed = json.loads(val)
                return parsed if isinstance(parsed, list) else [parsed]
            except (json.JSONDecodeError, TypeError):
                return []
        return []

    def _apply_swebench_test_patch(
        self, task: CodingTask, workspace: Workspace, sandbox: LocalSandbox,
    ) -> None:
        """Apply the SWE-bench test_patch to expose bug tests before running."""
        test_patch = task.metadata.get("test_patch", "")
        if not test_patch:
            return
        # Write test patch to a file and apply it
        patch_file = workspace.root / "_swebench_test_patch.diff"
        patch_file.write_text(test_patch + "\n", encoding="utf-8")
        result = sandbox.run_command(
            f"git apply --whitespace=nowarn -C0 {patch_file}",
            workspace.root, timeout=30, logs_dir=workspace.sandbox_logs_dir,
        )
        if result.exit_code != 0:
            # Try with even more permissive flags
            result = sandbox.run_command(
                f"git apply --whitespace=nowarn -C0 --3way {patch_file}",
                workspace.root, timeout=30, logs_dir=workspace.sandbox_logs_dir,
            )
        try:
            patch_file.unlink()
        except OSError:
            pass
        # Stage and commit test changes so they persist across git operations
        sandbox.run_command("git add -A", workspace.root, timeout=30)
        sandbox.run_command(
            'git commit --allow-empty -m "swebench test patch"',
            workspace.root, timeout=30,
        )

    def _evaluate_swebench_patch(
        self, task: CodingTask, workspace: Workspace, sandbox: LocalSandbox, timeout: int = 60,
    ) -> tuple[bool, str]:
        """Evaluate using SWE-bench criteria: FAIL_TO_PASS must pass, PASS_TO_PASS must not regress.

        Returns (success, detail_message).
        """
        fail_to_pass = self._parse_swebench_list(task.metadata.get("fail_to_pass", []))
        pass_to_pass = self._parse_swebench_list(task.metadata.get("pass_to_pass", []))

        if not fail_to_pass:
            # Not a SWE-bench task; fall back to standard test_command
            fb = sandbox.run_tests(task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=timeout)
            return fb.result == "passed", fb.observed_summary or ""

        ftp_passed = 0
        ftp_total = len(fail_to_pass)
        ftp_details: list[str] = []
        for test_id in fail_to_pass:
            cmd = f"python -m pytest {test_id} -x --no-header -q"
            result = sandbox.run_command(cmd, workspace.root, timeout=timeout, logs_dir=workspace.sandbox_logs_dir)
            passed = result.exit_code == 0
            if passed:
                ftp_passed += 1
            else:
                ftp_details.append(f"FAIL {test_id}: {result.stdout[-200:]} {result.stderr[-200:]}")

        ptp_passed = 0
        ptp_total = len(pass_to_pass) if pass_to_pass else 0
        ptp_details: list[str] = []
        # Sample up to 10 PASS_TO_PASS tests to keep evaluation fast
        sampled_ptp = pass_to_pass[:10] if pass_to_pass else []
        for test_id in sampled_ptp:
            cmd = f"python -m pytest {test_id} -x --no-header -q"
            result = sandbox.run_command(cmd, workspace.root, timeout=timeout, logs_dir=workspace.sandbox_logs_dir)
            if result.exit_code == 0:
                ptp_passed += 1
            else:
                ptp_details.append(f"REGRESS {test_id}")

        ftp_ok = ftp_passed == ftp_total
        ptp_ok = ptp_passed == len(sampled_ptp) if sampled_ptp else True
        success = ftp_ok and ptp_ok

        detail_parts = [f"FAIL_TO_PASS: {ftp_passed}/{ftp_total}"]
        if sampled_ptp:
            detail_parts.append(f"PASS_TO_PASS: {ptp_passed}/{len(sampled_ptp)}")
        if ftp_details:
            detail_parts.append("; ".join(ftp_details[:3]))
        if ptp_details:
            detail_parts.append("; ".join(ptp_details[:3]))
        return success, " | ".join(detail_parts)

    def _finalize_result(
        self,
        success: bool,
        run_id: str,
        task: CodingTask,
        workspace: Workspace,
        wm: WorkspaceManager,
        sandbox: LocalSandbox,
        metrics: dict[str, Any],
        started: float,
        final_patch: str,
    ) -> TaskResult:
        """Finalize a baseline run: compute final metrics and persist artifacts."""
        elapsed = time.time() - started
        metrics["wall_clock_time"] = elapsed
        metrics["final_success_rate"] = 1.0 if success else 0.0
        metrics["patch_correctness"] = success
        metrics["cost_to_success"] = metrics["tool_call_count"] if success else None

        if not success and not metrics.get("had_first_failure"):
            metrics["had_first_failure"] = metrics.get("iterations", 0) > 0

        # Persist patch
        patch_path = workspace.run_dir / "final.patch"
        patch_path.parent.mkdir(parents=True, exist_ok=True)
        patch_path.write_text(final_patch, encoding="utf-8")

        # Persist metrics
        metrics_path = workspace.run_dir / "metrics.json"
        metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")

        # Export diff (fall back to the generated patch if nothing was applied)
        try:
            diff = wm.final_diff(workspace.root, base_ref=workspace.initial_commit)
            if not diff:
                diff = final_patch
        except Exception:
            diff = final_patch

        return TaskResult(
            run_id=run_id,
            task_id=task.task_id,
            success=success,
            final_patch=diff,
            metrics=metrics,
            report_path=str(workspace.run_dir / "metrics.json"),
            events_path=None,
        )

    def _run_direct_local_retry(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Direct retry loop: apply patch, test, retry on top of current workspace with errors."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "direct_local_retry"

        max_iterations = min(
            agent.options.get("max_iterations", self.config.runtime.max_iterations),
            self.config.runtime.max_iterations,
        )
        success = False
        final_patch = ""
        last_error = ""

        try:
            for iteration in range(max_iterations):
                metrics["iterations"] = iteration + 1
                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Prompt the model to update the current code given the previous error
                messages = [
                    ChatMessage(role="system", content=(
                        "You are a coding agent performing direct local retries. "
                        "Produce a unified diff patch to modify the current files to fix the issue. "
                        "Output ONLY the raw unified diff, starting with 'diff --git'. Do NOT explain."
                    )),
                    ChatMessage(
                        role="user",
                        content=f"Task: {task.description}\nTarget files: {task.target_files}\nTest: {task.test_command}\n\nFiles Content:\n{json.dumps(file_contents)}\n\nPrevious Error:\n{last_error or 'None'}"
                    ),
                ]
                _, response = self._call_model(gateway, executor_config, messages, str)
                metrics["tool_call_count"] += 1
                if not response:
                    continue

                from bagel.sandbox.patch_utils import extract_patch
                patch = extract_patch(response.raw_text).patch or response.raw_text
                if not patch:
                    continue

                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1
                if patch_result.exit_code != 0:
                    last_error = f"Patch failed to apply: {patch_result.stderr}"
                    continue

                final_patch = patch
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=self.config.probe.timeout_seconds
                )
                metrics["tool_call_count"] += 1

                if feedback.result == "passed":
                    success = True
                    break
                else:
                    last_error = feedback.observed_summary or "Tests failed."

            self._flush_token_metrics(metrics)
            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _run_codex_like(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Codex-like: sandbox-and-retry. Rolls back the workspace between every failing retry."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "codex_like"

        max_iterations = min(
            agent.options.get("max_iterations", self.config.runtime.max_iterations),
            self.config.runtime.max_iterations,
        )
        success = False
        final_patch = ""
        last_error = ""

        try:
            for iteration in range(max_iterations):
                metrics["iterations"] = iteration + 1

                # Rollback sandbox workspace to the original initial state
                if iteration > 0:
                    _restore_run_workspace(sandbox, workspace.root)

                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Propose a fresh fix from scratch with error feedback
                messages = [
                    ChatMessage(role="system", content=(
                        "You are a Codex-like agent. Propose a clean fix from the initial clean state. "
                        "Output ONLY raw unified diff, starting with 'diff --git'. Do NOT explain."
                    )),
                    ChatMessage(
                        role="user",
                        content=f"Task: {task.description}\nTarget files: {task.target_files}\nTest: {task.test_command}\n\nFiles Content:\n{json.dumps(file_contents)}\n\nPrevious Failed Attempt Feedback:\n{last_error or 'None'}"
                    ),
                ]
                _, response = self._call_model(gateway, executor_config, messages, str)
                metrics["tool_call_count"] += 1
                if not response:
                    continue

                from bagel.sandbox.patch_utils import extract_patch
                patch = extract_patch(response.raw_text).patch or response.raw_text
                if not patch:
                    continue

                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1
                if patch_result.exit_code != 0:
                    last_error = f"Patch failed to apply: {patch_result.stderr}"
                    continue

                final_patch = patch
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=self.config.probe.timeout_seconds
                )
                metrics["tool_call_count"] += 1

                if feedback.result == "passed":
                    success = True
                    break
                else:
                    last_error = feedback.observed_summary or "Tests failed."

            self._flush_token_metrics(metrics)
            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _run_claude_like(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """Claude-like: plan-act-test structured cycle."""
        self._reset_token_counters()
        started = time.time()
        sandbox = LocalSandbox()
        wm = WorkspaceManager(self.config.runtime.runs_dir)
        from bagel.schemas.base import new_id
        run_id = new_id("run")
        workspace = wm.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        gateway = ModelGateway()
        executor_config = self.config.models.get("executor")

        metrics: dict[str, Any] = self._empty_metrics()
        metrics["baseline_kind"] = "claude_like"

        max_iterations = min(
            agent.options.get("max_iterations", self.config.runtime.max_iterations),
            self.config.runtime.max_iterations,
        )
        success = False
        final_patch = ""
        current_plan = "No plan created yet."
        last_error = ""

        try:
            for iteration in range(max_iterations):
                metrics["iterations"] = iteration + 1
                file_contents = self._read_target_files(workspace.root, task.target_files)

                # Step 1: Revise/generate Plan
                plan_messages = [
                    ChatMessage(role="system", content="You are a senior system architect. Devise/update a brief technical plan (natural language steps) to solve this coding task."),
                    ChatMessage(role="user", content=f"Task: {task.description}\nTarget files: {task.target_files}\nTest: {task.test_command}\n\nFiles Content:\n{json.dumps(file_contents)}\n\nCurrent Plan:\n{current_plan}\n\nFeedback:\n{last_error or 'None'}")
                ]
                _, plan_resp = self._call_model(gateway, executor_config, plan_messages, str)
                metrics["tool_call_count"] += 1
                if plan_resp:
                    current_plan = plan_resp.raw_text

                # Step 2: Generate Patch based on Plan
                messages = [
                    ChatMessage(role="system", content=(
                        "You are a coding assistant. Propose a unified diff patch strictly adhering to the technical plan. "
                        "Output ONLY raw unified diff, starting with 'diff --git'. Do NOT explain."
                    )),
                    ChatMessage(
                        role="user",
                        content=f"Task: {task.description}\nTarget files: {task.target_files}\nTest: {task.test_command}\n\nFiles Content:\n{json.dumps(file_contents)}\n\nTechnical Plan to follow:\n{current_plan}"
                    ),
                ]
                _, response = self._call_model(gateway, executor_config, messages, str)
                metrics["tool_call_count"] += 1
                if not response:
                    continue

                from bagel.sandbox.patch_utils import extract_patch
                patch = extract_patch(response.raw_text).patch or response.raw_text
                if not patch:
                    continue

                patch_result = sandbox.apply_patch(patch, workspace.root, workspace.sandbox_logs_dir)
                metrics["tool_call_count"] += 1
                if patch_result.exit_code != 0:
                    last_error = f"Patch failed to apply: {patch_result.stderr}"
                    continue

                final_patch = patch
                feedback = sandbox.run_tests(
                    task.test_command, workspace.root, workspace.sandbox_logs_dir, timeout=self.config.probe.timeout_seconds
                )
                metrics["tool_call_count"] += 1

                if feedback.result == "passed":
                    success = True
                    break
                else:
                    last_error = feedback.observed_summary or "Tests failed."

            self._flush_token_metrics(metrics)
            return self._finalize_result(
                success, run_id, task, workspace, wm, sandbox, metrics, started, final_patch
            )
        finally:
            pass

    def _run_openhands_like(self, task: CodingTask, agent: AgentConfig) -> TaskResult:
        """OpenHands-like: natural language thoughts + tool-actions loop without high-level FIG/belief/probe constraints."""
        metrics = self._empty_metrics()
        metrics["baseline_kind"] = "openhands_like"
        res = self._run_react(task, agent)
        res.metrics["baseline_kind"] = "openhands_like"
        return res
