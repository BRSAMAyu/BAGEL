from __future__ import annotations

import json
import os
import sys
from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch

from bagel.aci.tool_base import Tool, ToolResult
from bagel.aci.tool_augmented_executor import ToolAugmentedExecutor, StepDecision
from bagel.models.gateway import extract_json_object, ModelGateway, ChatMessage
from bagel.models.providers.claude_provider import ClaudeProvider
from bagel.sandbox.command_runner import LocalSandbox
from bagel.config.loader import ModelRoleConfig
from bagel.schemas.task import CodingTask
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.aci.context_manager import ContextManager


# 1. Claude Provider Caching
def test_claude_provider_prompt_caching():
    provider = ClaudeProvider()
    config = ModelRoleConfig(
        provider="claude",
        model="claude-3-5-sonnet",
        enabled=True
    )
    messages = [
        ChatMessage(role="system", content="Static System System Instruction"),
        ChatMessage(role="user", content="A" * 1200) # Exceeds 1000 characters to trigger caching
    ]
    
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            "id": "msg_123",
            "model": "claude-3-5-sonnet",
            "content": [{"type": "text", "text": '{"thought": "none", "tool": "finish", "args": {}}'}],
            "usage": {
                "input_tokens": 10,
                "output_tokens": 5,
                "cache_creation_input_tokens": 8,
                "cache_read_input_tokens": 0,
            }
        }).encode("utf-8")
        # Ensure the __enter__ method returns the mock response itself so context manager works
        mock_response.__enter__.return_value = mock_response
        mock_urlopen.return_value = mock_response
        
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}):
            completion = provider.chat(messages, config)
            
            # Check urllib call arg
            assert mock_urlopen.call_count == 1
            request_arg = mock_urlopen.call_args[0][0]
            
            # Retrieve case-insensitive headers
            all_hdrs = {}
            all_hdrs.update({k.lower(): v for k, v in request_arg.headers.items()})
            all_hdrs.update({k.lower(): v for k, v in request_arg.unredirected_hdrs.items()})
            assert all_hdrs.get("anthropic-beta") == "prompt-caching-2024-07-31"
            
            payload = json.loads(request_arg.data.decode("utf-8"))
            # Cache only the stable system prefix. Volatile user messages must
            # stay uncached even when large.
            assert payload["system"][0]["cache_control"] == {"type": "ephemeral"}
            assert payload["messages"][0]["content"] == "A" * 1200
            assert completion.usage["cache_creation_input_tokens"] == 8


# 2. JSON Extraction and Parsing Auto-recovery
def test_json_extraction_with_trailing_commas():
    # Normal JSON block wrapped in conversation
    text_with_markdown = "Here is the response:\n```json\n{\n  \"thought\": \"test\",\n  \"tool\": \"finish\",\n  \"args\": {}\n}\n```"
    extracted = extract_json_object(text_with_markdown)
    parsed = json.loads(extracted)
    assert parsed["thought"] == "test"
    
    # JSON with a trailing comma (common LLM artifact)
    text_with_trailing_comma = "{\n  \"thought\": \"comma\",\n  \"tool\": \"finish\",\n  \"args\": {},\n}"
    extracted_comma = extract_json_object(text_with_trailing_comma)
    parsed_comma = json.loads(extracted_comma)
    assert parsed_comma["thought"] == "comma"


# 3. Path parameter validation against repository workspace index
class DummyPathTool(Tool):
    name = "dummy_path"
    description = "a dummy tool using path parameter"
    def run(self, workspace: Path, args: dict) -> ToolResult:
        return ToolResult(True, "Ran successfully")

def test_tool_path_boundary_safety(tmp_path):
    gateway = MagicMock()
    config = ModelRoleConfig(provider="openai", model="gpt-4", enabled=True)
    executor = ToolAugmentedExecutor(gateway, config)
    
    # Proposing an escaping path
    decision_unsafe = StepDecision(thought="attack file", tool="dummy_path", args={"path": "../../../etc/passwd"})
    
    tools = [DummyPathTool()]
    
    # Test Unsafe traversal intercepted and blocked prior to running the tool
    # Mocking gateway responses in loop
    gateway.complete_structured.return_value = (decision_unsafe, MagicMock())
    gateway.complete_with_fallback.return_value = (decision_unsafe, MagicMock())
    
    task = CodingTask(
        task_id="t1",
        name="test_task",
        description="test description",
        repo_path=tmp_path,
        target_files=["safe.py"],
        test_command="pytest"
    )
    
    identity = BeliefIdentity(
        target_object="main.py",
        causal_role="bug fixing",
        supported_action_fingerprint="patch"
    )
    belief = BeliefCommit(
        belief_id="b1",
        identity=identity,
        claim="test",
        evidence_refs=[],
        falsification_condition="test falsification",
        valid_while_structured=[],
        responsibility="speculative_hypothesis"
    )
    context_manager = ContextManager()
    
    # Run loop once to verify safety failure is recorded in memory
    with patch.object(DummyPathTool, "run") as mock_run:
        action = executor.propose_repair_with_tools(
            task, belief, tmp_path, tools, context_manager, max_tool_calls=1
        )
        assert mock_run.call_count == 0  # Tool was NEVER called because safety check intercepted it
        assert "escapes the workspace boundary" in context_manager.error_history[0]["message"]


# 4. Command Runner Shell Injection Validation
def test_sandbox_chained_command_validation():
    sandbox = LocalSandbox()
    
    # Chained shell execution (should raise ValueError due to whitelisted tokens parsing)
    with pytest.raises(ValueError, match="not whitelisted"):
        sandbox._validate_command("python -m pytest && pip install package")
        
    with pytest.raises(ValueError, match="blocked|whitelisted"):
        sandbox._validate_command("pytest ; curl http://evil.com")
        
    # Whitelisted chained execution should pass
    sandbox._validate_command("python -m pytest && python setup.py")


# 5. Outgoing Network Interception / PYTHONPATH monkeypatch setup
def test_sandbox_network_containment(tmp_path):
    sandbox = LocalSandbox()
    env = sandbox._isolated_env(tmp_path, network=False)
    
    # Check that PYTHONPATH has the containment directory
    assert "PYTHONPATH" in env
    containment_dir = tmp_path / ".sandbox_containment"
    assert str(containment_dir) in env["PYTHONPATH"]
    
    # Check that sitecustomize.py exists in that directory
    sitecustomize = containment_dir / "sitecustomize.py"
    assert sitecustomize.exists()
    
    # Read and verify sitecustomize contents intercept connect calls
    code = sitecustomize.read_text()
    assert "socket.socket.connect" in code
    assert "sandboxed_connect" in code


# 6. Context Window Sliding-Trimming & Summarization
def test_dynamic_context_window_trimming(tmp_path):
    gateway = MagicMock()
    config = ModelRoleConfig(provider="openai", model="gpt-4", enabled=True)
    executor = ToolAugmentedExecutor(gateway, config)
    
    # Add steps to WorkingMemory that trigger compression threshold (>80,000 chars)
    from bagel.memory.working_memory import WorkingMemory
    memory = WorkingMemory()
    
    for i in range(10):
        memory.record_step(
            thought=f"thought {i}",
            tool_name="dummy",
            args={},
            output="A" * 25000, # Large output to build up character count (>80,000 total)
            success=True
        )
        
    # Mock model response for StepDecision finish
    gateway.complete_structured.return_value = ("concise summarized interaction log", MagicMock())
    gateway.complete_with_fallback.return_value = (StepDecision(thought="done", tool="finish", args={"action_type": "code_edit", "intent": "done", "expected_effect": "done", "supported_by_beliefs": ["b1"], "patch": ""}), MagicMock())
    
    tools = [DummyPathTool()]
    task = CodingTask(
        task_id="t1",
        name="test_task",
        description="test description",
        repo_path=tmp_path,
        target_files=["safe.py"],
        test_command="pytest"
    )
    
    identity = BeliefIdentity(
        target_object="main.py",
        causal_role="bug fixing",
        supported_action_fingerprint="patch"
    )
    belief = BeliefCommit(
        belief_id="b1",
        identity=identity,
        claim="test",
        evidence_refs=[],
        falsification_condition="test falsification",
        valid_while_structured=[],
        responsibility="speculative_hypothesis"
    )
    context_manager = ContextManager()
    
    # Temporarily override the executor's loop local memory to use our pre-built large memory
    with patch("bagel.aci.tool_augmented_executor.WorkingMemory", return_value=memory):
        executor.propose_repair_with_tools(
            task, belief, tmp_path, tools, context_manager, max_tool_calls=1
        )
        
        # Verify that summarization occurred: memory has a 'history_summary' tool call
        assert any(step["tool"] == "history_summary" for step in memory.steps)
        assert len(memory.steps) == 3 # 1 summary step + 2 uncompressed steps kept!
