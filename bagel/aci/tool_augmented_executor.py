from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from bagel.aci.context_manager import ContextManager
from bagel.aci.execution_context import ExecutionContext
from bagel.aci.tool_base import Tool
from bagel.config.loader import ModelRoleConfig
from bagel.memory.working_memory import WorkingMemory
from bagel.models.gateway import ChatMessage, ModelGateway
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.task import CodingTask


class StepDecision(BaseModel):
    thought: str
    tool: str
    args: dict[str, Any]


class ToolAugmentedExecutor:
    """Cognitive Executor managing step-by-step interactive tool execution within iteration turns."""

    def __init__(self, gateway: ModelGateway, role_config: ModelRoleConfig, fallback: Any = None, execution_context: ExecutionContext | None = None) -> None:
        self.gateway = gateway
        self.role_config = role_config
        self.fallback = fallback
        self.execution_context = execution_context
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
        """Interact with tools to search, analyze, and generate precise code revisions."""
        memory = WorkingMemory()
        tools_desc = "\n".join(f"- {t.name}: {t.description}" for t in tools)
        tool_map = {t.name: t for t in tools}

        # If LLM model is disabled, perform deterministic fallback immediately
        if not self.role_config or not self.role_config.enabled:
            if self.fallback:
                from bagel.schemas.feedback import FeedbackNode
                dummy_feedback = FeedbackNode(
                    source="sandbox",
                    result="error",
                    observed_summary="Pre-tool execution fallback",
                    raw_output_ref="",
                    signal_quality="valid_signal",
                )
                return self.fallback.propose_repair_action(task, workspace, belief, dummy_feedback)
            else:
                return ActionProposal(
                    action_type="code_edit",
                    intent="Deterministic default patch",
                    expected_effect="None",
                    supported_by_beliefs=[belief.belief_id],
                    patch=" ",
                )

        for call_idx in range(max_tool_calls):
            # Dynamic Sliding-Window Context Trimming/Compression
            # Use verbose history for size checking since format_history_for_model auto-compacts
            verbose_history = memory._verbose_history()
            history_str = memory.format_history_for_model()
            # If history grows beyond ~50k tokens (approx 200,000 characters) and has at least 3 steps, compress early steps
            if len(verbose_history) > 200000 and len(memory.steps) >= 3:
                try:
                    steps_to_compress = memory.steps[:-2]
                    steps_to_keep = memory.steps[-2:]
                    
                    early_history_text = ""
                    for idx, step in enumerate(steps_to_compress):
                        early_history_text += (
                            f"=== Step {idx+1} ===\n"
                            f"Thought: {step['thought']}\n"
                            f"Tool: {step['tool']}({step['args']})\n"
                            f"Status: {'Success' if step['success'] else 'Failure'}\n"
                            f"Output: {step['output']}\n\n"
                        )
                    
                    summary_prompt = (
                        f"Summarize the following tool execution history of a coding agent. "
                        f"Specify what findings were uncovered, what files were viewed/modified, and what results were observed. "
                        f"Keep it concise but preserve all vital landmarks and filenames:\n\n"
                        f"{early_history_text}"
                    )
                    
                    summary_text, _ = self.gateway.complete_structured(
                        "executor",
                        self.role_config,
                        [
                            ChatMessage(role="system", content="You are a helpful assistant that summarizes history to save context window space."),
                            ChatMessage(role="user", content=summary_prompt),
                        ],
                        str,
                    )
                    
                    memory.steps = [
                        {
                            "thought": "Summarization of early tool execution steps to free up context window.",
                            "tool": "history_summary",
                            "args": {"steps_compressed": len(steps_to_compress)},
                            "output": summary_text,
                            "success": True,
                        }
                    ] + steps_to_keep
                except Exception:
                    # Fallback to deterministic compression by truncating old outputs
                    for step in memory.steps[:-2]:
                        if isinstance(step.get("output"), str) and len(step["output"]) > 500:
                            step["output"] = step["output"][:500] + "\n... [Output truncated to preserve context budget] ..."

            context = context_manager.get_context_for_model("patch_generation")

            prompt = {
                "task": task.model_dump(mode="json"),
                "belief": belief.model_dump(mode="json"),
                "tools_available": tools_desc,
                "history": memory.format_history_for_model(),
                "context": context,
                "instruction": (
                    "Determine the next tool step to run. You must output a JSON matching the StepDecision schema "
                    "containing: 'thought' (reasoning for action), 'tool' (name of tool or 'finish' to terminate), "
                    "and 'args' (dictionary of tool inputs or final ActionProposal object if terminating)."
                )
            }

            try:
                decision, response = self.gateway.complete_structured(
                    "executor",
                    self.role_config,
                    [
                        ChatMessage(role="system", content="You are a tool-use coding executor inside BAGEL-Coder."),
                        ChatMessage(role="user", content=json.dumps(prompt, ensure_ascii=False)),
                    ],
                    StepDecision,
                )
                self._responses.append(response)

                if decision.tool == "finish":
                    final_action = ActionProposal.model_validate(decision.args)
                    return final_action

                target_tool = tool_map.get(decision.tool)
                if not target_tool:
                    memory.record_step(
                        decision.thought,
                        decision.tool,
                        decision.args,
                        f"Error: Tool '{decision.tool}' not found.",
                        False
                    )
                    continue

                # Intercept and validate file path arguments against workspace boundary
                path_keys = [
                    "path", "file", "filepath", "src", "dest", "to",
                    "directory", "dir", "target", "output",
                ]
                escaped_path = False
                escaped_path_val = ""
                for pkey in path_keys:
                    pvalue = decision.args.get(pkey)
                    if isinstance(pvalue, str) and pvalue:
                        from bagel.aci.tool_base import validate_path_in_workspace
                        resolved = validate_path_in_workspace(workspace, pvalue)
                        if resolved is None:
                            escaped_path = True
                            escaped_path_val = pvalue
                            break
                if not escaped_path:
                    # Also check nested args (e.g. args["options"]["path"])
                    for _key, val in decision.args.items():
                        if isinstance(val, dict):
                            for nested_key in path_keys:
                                nested_val = val.get(nested_key)
                                if isinstance(nested_val, str) and nested_val:
                                    from bagel.aci.tool_base import validate_path_in_workspace
                                    resolved = validate_path_in_workspace(workspace, nested_val)
                                    if resolved is None:
                                        escaped_path = True
                                        escaped_path_val = nested_val
                                        break
                        if escaped_path:
                            break

                if escaped_path:
                    from bagel.aci.tool_base import ToolResult
                    tool_res = ToolResult(
                        success=False,
                        output="",
                        error=f"Security error: path '{escaped_path_val}' escapes the workspace boundary."
                    )
                elif self.execution_context is not None:
                    perm_decision = self.execution_context.check_permission(decision.tool, decision.args)
                    if perm_decision != "allow":
                        from bagel.aci.tool_base import ToolResult
                        tool_res = ToolResult(
                            success=False,
                            output="",
                            error=f"Permission denied: tool '{decision.tool}' blocked by policy (decision: {perm_decision})."
                        )
                    else:
                        tool_res = target_tool.run(workspace, decision.args)
                else:
                    tool_res = target_tool.run(workspace, decision.args)

                if decision.tool == "view" and tool_res.success:
                    file_path = decision.args.get("path")
                    if file_path:
                        try:
                            full_path = workspace / file_path
                            if full_path.exists():
                                content = full_path.read_text(encoding="utf-8")
                                context_manager.file_cache[file_path] = content
                        except Exception:
                            pass

                memory.record_step(
                    decision.thought,
                    decision.tool,
                    decision.args,
                    tool_res.output if tool_res.success else (tool_res.error or "Unknown tool error"),
                    tool_res.success
                )

                if not tool_res.success and tool_res.error:
                    context_manager.record_error({"message": tool_res.error})
                else:
                    context_manager.record_finding(f"Ran {decision.tool} successfully.")

            except Exception as exc:
                if self.fallback:
                    from bagel.schemas.feedback import FeedbackNode
                    dummy_feedback = FeedbackNode(
                        source="sandbox",
                        result="error",
                        observed_summary=str(exc),
                        raw_output_ref="",
                        signal_quality="valid_signal",
                    )
                    return self.fallback.propose_repair_action(task, workspace, belief, dummy_feedback)
                else:
                    return ActionProposal(
                        action_type="code_edit",
                        intent=f"Execution error fallback: {exc}",
                        expected_effect="None",
                        supported_by_beliefs=[belief.belief_id],
                        patch=" ",
                    )

        # Max tool calls reached
        if self.fallback:
            from bagel.schemas.feedback import FeedbackNode
            dummy_feedback = FeedbackNode(
                source="sandbox",
                result="error",
                observed_summary="Max tool calls exhausted",
                raw_output_ref="",
                signal_quality="valid_signal",
            )
            return self.fallback.propose_repair_action(task, workspace, belief, dummy_feedback)

        return ActionProposal(
            action_type="code_edit",
            intent="Tool use calls exhausted limit",
            expected_effect="None",
            supported_by_beliefs=[belief.belief_id],
            patch=" ",
        )
