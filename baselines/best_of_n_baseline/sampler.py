import logging
from typing import List, Dict, Any
from minisweagent.agents.default import DefaultAgent
from minisweagent import Environment, Model

class BestOfNSampler:
    """
    Best-of-N Baseline Sampler.
    Executes cost-balanced multi-attempt sampling under diverse temperature settings,
    performs environment git resets between runs, and scores patches based on test execution.
    """
    def __init__(self, model: Model, env: Environment, n: int = 3):
        self.model = model
        self.env = env
        self.n = n
        self.logger = logging.getLogger("bagel.baselines.best_of_n.sampler")

    def run_multi_attempts(self, task: str, base_config: Dict[str, Any]) -> Dict[str, Any]:
        attempts = []
        for attempt_idx in range(self.n):
            self.logger.info(f"Best-of-N Attempt {attempt_idx + 1}/{self.n} starting.")
            
            # Reset workspace environment to avoid pollution from previous attempts
            if attempt_idx > 0:
                self.logger.info("Resetting workspace container using git reset.")
                self.env.execute({"command": "git reset --hard && git clean -fd"})
            
            # Configure high temperature to ensure diverse samples
            config = base_config.copy()
            config.setdefault("model", {})
            config["model"].setdefault("model_kwargs", {})
            config["model"]["model_kwargs"]["temperature"] = 0.7
            
            # Instantiate agent and execute run
            agent = DefaultAgent(self.model, self.env, **config.get("agent", {}))
            result = agent.run(task)
            
            # Run SUT test suite to evaluate patch correctness
            test_run = self.env.execute({"command": "pytest"})
            test_output = test_run.get("output", "")
            test_failed = test_run.get("returncode", 0) != 0 or "fail" in test_output.lower()
            
            score = 1.0 if not test_failed else 0.0
            
            attempts.append({
                "attempt_idx": attempt_idx,
                "result": result,
                "score": score,
                "patch": result.get("submission", "")
            })
            self.logger.info(f"Attempt {attempt_idx + 1} finished with score: {score}")
            
        # Select best patch
        best_attempt = max(attempts, key=lambda x: x["score"])
        self.logger.info(f"Best-of-N Sampler finished. Best score: {best_attempt['score']}")
        return best_attempt
