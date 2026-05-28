from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from bagel.aci.context_manager import ContextManager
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

    def __init__(self, gateway: ModelGateway, role_config: ModelRoleConfig, fallback: Any = None) -> None:
        self.gateway = gateway
        self.role_config = role_config
        self.fallback = fallback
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
                    patch="",
                )

        for call_idx in range(max_tool_calls):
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
                        patch="",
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
            patch="",
        )
