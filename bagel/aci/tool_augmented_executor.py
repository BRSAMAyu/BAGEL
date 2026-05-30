from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

from bagel.aci.context_manager import ContextManager
from bagel.aci.execution_context import ExecutionContext
from bagel.aci.tool_base import Tool, ToolResult, validate_path_in_workspace
from bagel.config.loader import ModelRoleConfig
from bagel.memory.working_memory import WorkingMemory
from bagel.models.gateway import ChatMessage, ModelGateway
from bagel.models.provider_capabilities import supports_native_tool_use
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.task import CodingTask


TOOL_HISTORY_SUMMARY_THRESHOLD_CHARS = 80_000


class StepDecision(BaseModel):
    thought: str
    tool: str
    args: dict[str, Any]


class ToolAugmentedExecutor:
    """Cognitive executor managing step-by-step tool use inside repair turns."""

    def __init__(
        self,
        gateway: ModelGateway,
        role_config: ModelRoleConfig | None,
        fallback: Any = None,
        execution_context: ExecutionContext | None = None,
        event_callback: Callable[[str, dict[str, Any], str | None], None] | None = None,
    ) -> None:
        self.gateway = gateway
        self.role_config = role_config
        self.fallback = fallback
        self.execution_context = execution_context
        self.event_callback = event_callback
        self._responses: list[Any] = []

    def pop_model_responses(self) -> list[Any]:
        responses = self._responses
        self._responses = []
        return responses

    def propose_repair_with_tools(
        self,
        task: CodingTask,
        belief: BeliefCommit,
        workspace: Path,
        tools: list[Tool],
        context_manager: ContextManager,
        max_tool_calls: int = 10,
    ) -> ActionProposal:
        """Use ACI tools to inspect/edit, then return a diff-backed action."""
        if not self.role_config or not self.role_config.enabled:
            return self._fallback_action(task, belief, workspace, "model disabled")

        memory = WorkingMemory()
        tool_map = {tool.name: tool for tool in tools}
        tools_desc = "\n".join(f"- {tool.name}: {tool.description}" for tool in tools)

        for _call_idx in range(max_tool_calls):
            self._maybe_summarize_history(memory)
            prompt = {
                "task": task.model_dump(mode="json"),
                "belief": belief.model_dump(mode="json"),
                "tools_available": tools_desc,
                "history": memory.format_history_for_model(),
                "context": context_manager.get_context_for_model("patch_generation"),
                "instruction": (
                    "Determine the next tool step. Return StepDecision JSON with thought, tool, and args. "
                    "Use str_replace and insert to edit files directly. Do not generate diff patches. "
                    "Call tool 'finish' with args {\"reason\": \"done\"} when all edits are complete."
                ),
            }

            try:
                decision = self._next_decision(prompt, tools)
            except Exception as exc:
                return self._fallback_action(task, belief, workspace, str(exc))

            if decision.tool == "finish":
                return self._finish_action(task, belief, workspace, decision)

            target_tool = tool_map.get(decision.tool)
            if target_tool is None:
                memory.record_step(decision.thought, decision.tool, decision.args, f"Error: Tool '{decision.tool}' not found.", False)
                continue

            tool_res = self._run_tool(target_tool, decision, workspace)
            output = tool_res.output if tool_res.success else (tool_res.error or "Unknown tool error")
            if decision.tool == "view" and tool_res.success:
                self._cache_viewed_file(context_manager, workspace, decision.args)

            memory.record_step(decision.thought, decision.tool, decision.args, output, tool_res.success)
            self._emit_tool_step(
                thought=decision.thought,
                tool=decision.tool,
                args=decision.args,
                output=output,
                success=tool_res.success,
            )
            if tool_res.success:
                context_manager.record_finding(f"Ran {decision.tool} successfully.")
            else:
                context_manager.record_error({"message": output})

        return self._fallback_action(task, belief, workspace, "max tool calls exhausted")

    def _next_decision(self, prompt: dict[str, Any], tools: list[Tool]) -> StepDecision:
        assert self.role_config is not None
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "You are a tool-use coding executor inside BAGEL-Coder. "
                    "Use available tools to explore and edit files directly. "
                    "Prefer str_replace for code changes. "
                    "Call tool 'finish' with args {\"reason\": \"done\"} when complete."
                ),
            ),
            ChatMessage(role="user", content=json.dumps(prompt, ensure_ascii=False)),
        ]
        native_provider = None
        if isinstance(self.gateway, ModelGateway):
            native_provider = self.gateway.providers.get(self.role_config.provider)
        use_native_transport = (
            isinstance(self.gateway, ModelGateway)
            and native_provider is not None
            and supports_native_tool_use(self.role_config.provider)
            and hasattr(native_provider, "chat_with_tools")
        )
        if use_native_transport:
            payload, response = self.gateway.complete_tool_call("executor", self.role_config, messages, _tool_schemas(tools))
            decision = StepDecision.model_validate(payload)
        else:
            decision, response = self.gateway.complete_structured("executor", self.role_config, messages, StepDecision)
        self._responses.append(response)
        return decision

    def _maybe_summarize_history(self, memory: WorkingMemory) -> None:
        verbose_history = memory._verbose_history()
        if len(verbose_history) <= TOOL_HISTORY_SUMMARY_THRESHOLD_CHARS or len(memory.steps) < 3:
            return
        assert self.role_config is not None
        try:
            steps_to_compress = memory.steps[:-2]
            steps_to_keep = memory.steps[-2:]
            early_history_text = ""
            for idx, step in enumerate(steps_to_compress):
                early_history_text += (
                    f"=== Step {idx + 1} ===\n"
                    f"Thought: {step['thought']}\n"
                    f"Tool: {step['tool']}({step['args']})\n"
                    f"Status: {'Success' if step['success'] else 'Failure'}\n"
                    f"Output: {step['output']}\n\n"
                )
            summary_text, _ = self.gateway.complete_structured(
                "executor",
                self.role_config,
                [
                    ChatMessage(role="system", content="Summarize tool history while preserving vital filenames and findings."),
                    ChatMessage(role="user", content=early_history_text),
                ],
                str,
            )
            memory.steps = [
                {
                    "thought": "Summarized early tool execution steps to free context.",
                    "tool": "history_summary",
                    "args": {"steps_compressed": len(steps_to_compress)},
                    "output": summary_text,
                    "success": True,
                }
            ] + steps_to_keep
        except Exception:
            for step in memory.steps[:-2]:
                if isinstance(step.get("output"), str) and len(step["output"]) > 500:
                    step["output"] = step["output"][:500] + "\n... [Output truncated to preserve context budget] ..."

    def _run_tool(self, target_tool: Tool, decision: StepDecision, workspace: Path) -> ToolResult:
        escaped_path = _first_escaping_path(workspace, decision.args)
        if escaped_path:
            return ToolResult(False, "", error=f"Security error: path '{escaped_path}' escapes the workspace boundary.")

        if self.execution_context is not None:
            perm_decision = self.execution_context.check_permission(decision.tool, decision.args)
            if perm_decision != "allow":
                return ToolResult(False, "", error=f"Permission denied: tool '{decision.tool}' blocked by policy (decision: {perm_decision}).")
        res = target_tool.run(workspace, decision.args)
        if res.success and decision.tool in {"str_replace", "insert", "run_command"}:
            from bagel.security.postcondition import check_postcondition
            # Capture current git diff
            captured_diff = ""
            for command in (["git", "diff", "HEAD"], ["git", "diff"]):
                try:
                    result = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=5)
                    captured_diff = result.stdout.strip()
                except Exception:
                    pass
                if captured_diff:
                    break

            if captured_diff:
                target_files = []
                if self.execution_context is not None and hasattr(self.execution_context, "target_files"):
                    target_files = self.execution_context.target_files or []
                if not target_files:
                    p = decision.args.get("path") or decision.args.get("file")
                    if p:
                        target_files = [p]

                post_res = check_postcondition(workspace, target_files, captured_diff)
                if post_res.suspicious:
                    try:
                        subprocess.run(["git", "reset", "--hard", "HEAD"], cwd=workspace, capture_output=True, timeout=5)
                    except Exception:
                        pass
                    return ToolResult(
                        success=False,
                        output="",
                        error=(
                            f"Postcondition security violation: {'; '.join(post_res.violations)}. "
                            f"Recommendation: {post_res.recommendation}. Changes reverted."
                        )
                    )
        return res

    @staticmethod
    def _cache_viewed_file(context_manager: ContextManager, workspace: Path, args: dict[str, Any]) -> None:
        file_path = args.get("path")
        if not file_path:
            return
        try:
            full_path = workspace / file_path
            if full_path.exists():
                context_manager.file_cache[file_path] = full_path.read_text(encoding="utf-8")
        except Exception:
            pass

    @staticmethod
    def _finish_action(task: CodingTask, belief: BeliefCommit, workspace: Path, decision: StepDecision) -> ActionProposal:
        captured_diff = ""
        for command in (["git", "diff", "HEAD"], ["git", "diff"]):
            try:
                result = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=10)
                captured_diff = result.stdout.strip()
            except Exception:
                captured_diff = ""
            if captured_diff:
                break
        if captured_diff:
            from bagel.sandbox.patch_utils import _deduplicate_diff
            captured_diff = _deduplicate_diff(captured_diff)
        return ActionProposal(
            action_type="code_edit",
            intent=f"Tool-augmented repair: {decision.args.get('reason', 'edits complete')}",
            expected_effect="Failing tests pass",
            supported_by_beliefs=[belief.belief_id],
            patch=captured_diff or " ",
            risk="medium",
            target_files=task.target_files,
        )

    def _fallback_action(self, task: CodingTask, belief: BeliefCommit, workspace: Path, reason: str) -> ActionProposal:
        if self.fallback:
            feedback = FeedbackNode(
                source="sandbox",
                result="error",
                observed_summary=reason,
                raw_output_ref="",
                signal_quality="valid_signal",
            )
            return self.fallback.propose_repair_action(task, workspace, belief, feedback)
        return ActionProposal(
            action_type="code_edit",
            intent=f"Tool execution fallback: {reason}",
            expected_effect="None",
            supported_by_beliefs=[belief.belief_id],
            patch=" ",
        )

    def _emit_tool_step(
        self,
        *,
        thought: str,
        tool: str,
        args: dict[str, Any],
        output: str,
        success: bool,
    ) -> None:
        if self.event_callback is None:
            return
        first_line = output.splitlines()[0] if output else ""
        try:
            self.event_callback(
                "ToolStepCompleted",
                {
                    "thought": thought,
                    "tool": tool,
                    "args": args,
                    "success": success,
                    "output_summary": first_line[:500],
                    "output_lines": len(output.splitlines()) if output else 0,
                },
                "tool_executor",
            )
        except Exception:
            pass


def _first_escaping_path(workspace: Path, args: dict[str, Any]) -> str:
    path_keys = {"path", "file", "filepath", "src", "dest", "to", "directory", "dir", "target", "output"}
    for key, value in args.items():
        if key in path_keys and isinstance(value, str) and value:
            if validate_path_in_workspace(workspace, value) is None:
                return value
        if isinstance(value, dict):
            nested = _first_escaping_path(workspace, value)
            if nested:
                return nested
    return ""


def _tool_schemas(tools: list[Tool]) -> list[dict[str, Any]]:
    schemas = [
        {
            "name": tool.name,
            "description": tool.description,
            "parameters": {"type": "object", "additionalProperties": True},
        }
        for tool in tools
    ]
    schemas.append(
        {
            "name": "finish",
            "description": "Finish the tool-use loop after all required edits and checks are complete.",
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "additionalProperties": True,
            },
        }
    )
    return schemas
