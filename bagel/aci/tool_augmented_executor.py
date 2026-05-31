from __future__ import annotations

import json
import re
import subprocess
import time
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
_LOCALIZATION_STOPWORDS = {
    "a",
    "an",
    "and",
    "after",
    "before",
    "bug",
    "code",
    "does",
    "error",
    "fail",
    "failure",
    "fix",
    "for",
    "from",
    "function",
    "issue",
    "into",
    "model",
    "not",
    "problem",
    "python",
    "return",
    "should",
    "task",
    "test",
    "tests",
    "that",
    "the",
    "this",
    "through",
    "to",
    "use",
    "using",
    "while",
    "with",
    "wrong",
}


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
        timeout_seconds: float = 300.0,
    ) -> ActionProposal:
        """Use ACI tools to inspect/edit, then return a diff-backed action."""
        if not self.role_config or not self.role_config.enabled:
            return self._fallback_action(task, belief, workspace, "model disabled")

        _start = time.time()
        memory = WorkingMemory()
        tool_map = {tool.name: tool for tool in tools}
        tools_desc = "\n".join(f"- {tool.name}: {tool.description}" for tool in tools)
        effective_max_tool_calls = max_tool_calls + 2 if not task.target_files else max_tool_calls
        if not task.target_files:
            self._seed_no_target_context(task, workspace, context_manager, tool_map)

        for _call_idx in range(effective_max_tool_calls):
            if time.time() - _start > timeout_seconds:
                return self._fallback_action(task, belief, workspace, "tool loop timeout")
            self._maybe_summarize_history(memory)
            instruction = (
                "Determine the next tool step. Return StepDecision JSON with thought, tool, and args. "
                "Use str_replace and insert to edit files directly. Do not generate diff patches. "
                "Call tool 'finish' with args {\"reason\": \"done\"} when all edits are complete."
            )
            if not task.target_files:
                instruction = (
                    "Determine the next tool step. Return StepDecision JSON with thought, tool, and args. "
                    "This task has no target_files, so you must first use search_dir or find_file to choose "
                    "a likely source file from the localization hints, then view the file before editing it. "
                    "Use str_replace and insert to edit files directly. Do not generate diff patches. "
                    "Do not call finish until you have inspected at least one candidate file and made a code edit."
                )
            prompt = {
                "task": task.model_dump(mode="json"),
                "belief": belief.model_dump(mode="json"),
                "tools_available": tools_desc,
                "history": memory.format_history_for_model(),
                "context": context_manager.get_context_for_model("patch_generation"),
                "instruction": instruction,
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

    def _seed_no_target_context(
        self,
        task: CodingTask,
        workspace: Path,
        context_manager: ContextManager,
        tool_map: dict[str, Tool],
    ) -> None:
        """Seed localization hints when the task did not provide target files.

        Many SWE-bench style tasks only provide a failing test and prose bug
        description. In that case, the tool loop starts with no file anchors,
        so we pre-compute lightweight repository search hints to avoid pushing
        the executor straight into the deterministic fallback.
        """
        context_manager.record_finding("No target_files were provided; seeded localization from task prose.")

        search_tool = tool_map.get("search_dir")
        if search_tool is None:
            return

        search_terms = _extract_localization_terms(f"{task.description}\n{task.test_command}")
        hit_count = 0
        for term in search_terms:
            if hit_count >= 4:
                break
            try:
                result = search_tool.run(workspace, {"pattern": term})
            except Exception:
                continue
            matches = result.metadata.get("matches") if isinstance(result.metadata, dict) else []
            if not matches:
                continue

            top_files = [m["file"] for m in matches[:4] if isinstance(m, dict) and m.get("file")]
            if not top_files:
                continue

            hit_count += 1
            context_manager.record_finding(f"Search term '{term}' hits: " + ", ".join(top_files))

        if hit_count > 0:
            return

        repo_map_tool = tool_map.get("repo_map")
        if repo_map_tool is None:
            return

        try:
            repo_map = repo_map_tool.run(workspace, {})
        except Exception:
            return
        if not repo_map.success or not repo_map.output:
            return

        file_lines: list[str] = []
        for line in repo_map.output.splitlines():
            if line.startswith("File: "):
                file_lines.append(line[len("File: ") :].strip())
            if len(file_lines) >= 12:
                break
        if file_lines:
            context_manager.record_finding("Repo map candidates: " + ", ".join(file_lines))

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
        try:
            return self._call_model(messages, tools)
        except Exception:
            # Fallback to deterministic executor
            raise

    def _call_model(self, messages: list[ChatMessage], tools: list[Tool]) -> StepDecision:
        """Call the model with context overflow recovery."""
        from bagel.models.gateway import ContextOverflowError
        from bagel.runtime.compaction import ContextCompactor

        native_provider = None
        if isinstance(self.gateway, ModelGateway):
            native_provider = self.gateway.providers.get(self.role_config.provider)
        use_native_transport = (
            isinstance(self.gateway, ModelGateway)
            and native_provider is not None
            and supports_native_tool_use(self.role_config.provider)
            and hasattr(native_provider, "chat_with_tools")
        )

        try:
            if use_native_transport:
                payload, response = self.gateway.complete_tool_call("executor", self.role_config, messages, _tool_schemas(tools))
                decision = StepDecision.model_validate(payload)
            else:
                decision, response = self.gateway.complete_with_fallback("executor", self.role_config, messages, StepDecision)
            self._responses.append(response)
            return decision
        except ContextOverflowError:
            # Context too long — compact and retry once
            msg_dicts = [m.model_dump(exclude_none=True) for m in messages]
            compactor = ContextCompactor()
            compacted, result = compactor.compact(msg_dicts, max_tokens=80_000)
            compacted_messages = [ChatMessage(**m) for m in compacted]

            if use_native_transport:
                payload, response = self.gateway.complete_tool_call("executor", self.role_config, compacted_messages, _tool_schemas(tools))
                decision = StepDecision.model_validate(payload)
            else:
                decision, response = self.gateway.complete_with_fallback("executor", self.role_config, compacted_messages, StepDecision)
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

    async def run_parallel_tools_async(self, safe_calls: list[tuple[Tool, StepDecision]], workspace: Path) -> list[ToolResult]:
        """Execute multiple concurrency-safe read-only tools in parallel using asyncio.gather."""
        import asyncio
        tasks = []
        for tool, decision in safe_calls:
            # We verify safety before launching each tool
            escaped_path = _first_escaping_path(workspace, decision.args)
            if escaped_path:
                async def _sec_err(p=escaped_path):
                    return ToolResult(False, "", error=f"Security error: path '{p}' escapes the workspace boundary.")
                tasks.append(_sec_err())
                continue

            if self.execution_context is not None:
                perm_decision = self.execution_context.check_permission(decision.tool, decision.args)
                if perm_decision != "allow":
                    async def _perm_err(t=decision.tool):
                        return ToolResult(False, "", error=f"Permission denied: tool '{t}' blocked by policy.")
                    tasks.append(_perm_err())
                    continue

            # Run in thread pool to execute the synchronous tool concurrently
            tasks.append(asyncio.to_thread(tool.run, workspace, decision.args))

        results = await asyncio.gather(*tasks)
        return list(results)

    def run_parallel_tools(self, safe_calls: list[tuple[Tool, StepDecision]], workspace: Path) -> list[ToolResult]:
        """Synchronous wrapper to execute concurrency-safe tools in parallel."""
        import asyncio
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop and loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(lambda: asyncio.run(self.run_parallel_tools_async(safe_calls, workspace)))
                return future.result()
        else:
            return asyncio.run(self.run_parallel_tools_async(safe_calls, workspace))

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


def _extract_localization_terms(text: str, limit: int = 6) -> list[str]:
    """Return a compact, ordered list of likely search terms for localization."""
    terms: list[str] = []
    seen: set[str] = set()
    for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]+", text):
        cleaned = token.strip("_")
        if len(cleaned) < 4:
            continue
        lower = cleaned.lower()
        if lower in _LOCALIZATION_STOPWORDS:
            continue
        if lower in seen:
            continue
        seen.add(lower)
        terms.append(cleaned)
        if len(terms) >= limit:
            break
    return terms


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
