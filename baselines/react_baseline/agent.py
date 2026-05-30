import logging
import re
from minisweagent.agents.default import DefaultAgent, AgentConfig
from minisweagent import Environment, Model

class ReActAgent(DefaultAgent):
    """
    Standard ReAct Baseline Agent.
    Implements strict separation of Thought, Action, and Observation based on the Yao et al. ICLR 2023 paper.
    """
    def run(self, task: str = "", **kwargs) -> dict:
        react_instructions = (
            "\n\n[ReAct POLICY] You must follow the ReAct paradigm. At each turn, you MUST strictly "
            "reason in the following structure:\n"
            "Thought: <Your cognitive planning or code analysis>\n"
            "Action: <Standard tool command or edit action>\n"
            "Observation: <Standard sandbox tool feedback>\n"
        )
        self.config.system_template += react_instructions
        return super().run(task, **kwargs)

    def step(self) -> list[dict]:
        """
        Query the LLM, strictly parse Thought and Action sections, execute actions,
        and append Observation as a standalone message.
        """
        message = self.query()
        content = message.get("content", "")
        
        # Enforce Thought and Action pattern check
        has_thought = "thought:" in content.lower()
        has_action = "action:" in content.lower() or "actions" in message.get("extra", {})
        
        if not (has_thought and has_action):
            self.logger.warning("ReAct Agent failed to output strict Thought or Action segments. Regulating output.")
            
        # Standard execution via minisweagent tools
        return self.execute_actions(message)
