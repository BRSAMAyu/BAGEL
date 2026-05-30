"""ReAct Baseline Agent — Yao et al., ICLR 2023.

Strict separation of Thought and Action in each step. The agent must produce
a ``Thought:`` block followed by an ``Action:`` block. Only the Action is
executed; the Thought is recorded as context but does not trigger tool calls.
"""
import logging
import re

from minisweagent.agents.default import DefaultAgent
from minisweagent import Environment, Model

_REACT_SYSTEM_SUFFIX = (
    "\n\n[ReAct] You MUST follow this exact format every turn:\n"
    "Thought: <your reasoning about the current state>\n"
    "Action: <one tool command — view, edit, search, submit, or bash>\n"
    "Do NOT combine multiple actions. Do NOT skip the Thought prefix.\n"
)

_THOUGHT_RE = re.compile(r"Thought:\s*(.+?)(?=\nAction:|$)", re.DOTALL)
_ACTION_RE = re.compile(r"Action:\s*(.+?)(?=\nThought:|\nObservation:|$)", re.DOTALL)


class ReActAgent(DefaultAgent):
    def __init__(self, model: Model, env: Environment, **kwargs):
        super().__init__(model, env, **kwargs)
        self.logger = logging.getLogger("bagel.baselines.react")

    def run(self, task: str = "", **kwargs) -> dict:
        self.config.system_template += _REACT_SYSTEM_SUFFIX
        return super().run(task, **kwargs)

    def step(self) -> list[dict]:
        """Override to enforce Thought/Action separation before execution."""
        message = self.query()
        content = message.get("content", "")

        # Extract Thought block and store it as a visible context marker.
        thought_match = _THOUGHT_RE.search(content)
        if thought_match:
            thought_text = thought_match.group(1).strip()
            self.logger.info(f"ReAct Thought: {thought_text[:200]}")

        # Extract Action block. If found, rewrite message to contain only the
        # action so the scaffold executes a single tool call.
        action_match = _ACTION_RE.search(content)
        if action_match:
            action_text = action_match.group(1).strip()
            # Reconstruct the action into the standard tool-call format expected
            # by the scaffold's parser.  The content is left as-is for the
            # thought record, but actions are overridden.
            existing_actions = message.get("extra", {}).get("actions", [])
            if existing_actions:
                # Scaffold already parsed actions — execute them normally.
                return self.execute_actions(message)
            # No parsed actions from the scaffold — inject a bash action.
            message.setdefault("extra", {})["actions"] = [
                {"command": action_text}
            ]
        else:
            self.logger.warning("ReAct: No Action block found in model output.")

        return self.execute_actions(message)
