"""Best-of-N Baseline Sampler.

Runs N independent agent attempts with diverse sampling (temperature > 0),
resets the workspace between attempts, and selects the best patch based on
actual test execution in the sandbox.
"""
import logging
from typing import Dict, Any

from minisweagent.agents.default import DefaultAgent, AgentConfig
from minisweagent import Environment, Model


class BestOfNSampler:
    def __init__(self, model: Model, env: Environment, n: int = 3):
        self.model = model
        self.env = env
        self.n = n
        self.logger = logging.getLogger("bagel.baselines.best_of_n")

    def run_multi_attempts(self, task: str, agent_config: Dict[str, Any]) -> Dict[str, Any]:
        attempts = []
        for idx in range(self.n):
            self.logger.info(f"Best-of-N attempt {idx + 1}/{self.n}")

            # Reset workspace to clean state
            if idx > 0:
                try:
                    self.env.execute({"command": "git reset --hard && git clean -fd"})
                except Exception:
                    self.logger.warning("Workspace reset failed.")

            # Create a fresh agent instance with a unique config copy
            config = dict(agent_config)
            agent = DefaultAgent(self.model, self.env, **config)
            result = agent.run(task)

            # Extract patch
            patch = result.get("submission", "")
            if not patch:
                # Try git diff as fallback
                try:
                    diff_res = self.env.execute({"command": "git diff"})
                    patch = diff_res.get("output", "") if isinstance(diff_res, dict) else str(diff_res)
                except Exception:
                    patch = ""

            # Score: run tests in sandbox
            score = 0.0
            if patch.strip():
                score = self._score_patch()

            attempts.append({
                "attempt_idx": idx,
                "score": score,
                "patch": patch,
                "exit_status": result.get("exit_status", ""),
                "cost": agent.cost,
            })
            self.logger.info(f"Attempt {idx + 1}: score={score}, cost=${agent.cost:.4f}")

        best = max(attempts, key=lambda a: (a["score"], -a["cost"]))
        self.logger.info(f"Selected attempt {best['attempt_idx'] + 1} (score={best['score']})")
        return best

    def _score_patch(self) -> float:
        """Run pytest in the sandbox and return a 0.0-1.0 score."""
        try:
            result = self.env.execute({"command": "python -m pytest -x -q --tb=no 2>&1 | tail -3"})
            output = result.get("output", "") if isinstance(result, dict) else str(result)
            output_lower = output.lower()
            if "passed" in output_lower and "failed" not in output_lower:
                return 1.0
            if "failed" in output_lower:
                # Partial credit: parse "X passed, Y failed"
                import re
                pass_match = re.search(r"(\d+) passed", output)
                fail_match = re.search(r"(\d+) failed", output)
                passed = int(pass_match.group(1)) if pass_match else 0
                failed = int(fail_match.group(1)) if fail_match else 1
                total = passed + failed
                return passed / total if total > 0 else 0.0
        except Exception:
            pass
        return 0.0
