"""Reflexion Baseline Agent — Shinn et al., NeurIPS 2023.

Implements the multi-attempt Reflexion protocol:
1. Run a complete agent attempt.
2. On test failure, generate a verbal reflection.
3. Reset the workspace (git reset --hard).
4. Start a new attempt with accumulated reflections injected into the prompt.
5. Repeat up to max_attempts.

The ``run()`` method is the standard entry point (matching DefaultAgent API)
and internally orchestrates the multi-attempt loop.
"""
import logging

from minisweagent.agents.default import DefaultAgent
from minisweagent import Environment, Model


class ReflexionAgent(DefaultAgent):
    def __init__(self, model: Model, env: Environment, **kwargs):
        super().__init__(model, env, **kwargs)
        self.reflections: list[str] = []
        self.logger = logging.getLogger("bagel.baselines.reflexion")

    def run(self, task: str = "", max_attempts: int = 3, **kwargs) -> dict:
        """Multi-attempt Reflexion loop — standard entry point."""
        last_result = {}
        for attempt in range(max_attempts):
            self.logger.info(f"Reflexion attempt {attempt + 1}/{max_attempts}")

            # Reset workspace between attempts
            if attempt > 0:
                try:
                    self.env.execute({"command": "git reset --hard && git clean -fd"})
                except Exception:
                    self.logger.warning("Workspace reset failed — continuing.")

            # Build system prompt with accumulated reflections
            system_prompt = self.config.system_template
            if self.reflections:
                system_prompt += "\n\n[PAST REFLECTIONS]\n"
                for idx, ref in enumerate(self.reflections):
                    system_prompt += f"Attempt {idx + 1} failed. Reflection: {ref}\n"
                system_prompt += "\nConsider these reflections carefully.\n"

            # Inject reflections by temporarily overriding the template
            original_template = self.config.system_template
            self.config.system_template = system_prompt

            # Reset message history for a fresh attempt.
            # Keep cumulative self.cost and self.n_calls across all attempts.
            self.messages = []

            # Run one complete attempt
            try:
                last_result = super().run(task=task, **kwargs)
            except Exception as e:
                self.logger.warning(f"Attempt {attempt + 1} crashed: {e}")
                last_result = {"exit_status": type(e).__name__, "submission": ""}

            # Restore original template
            self.config.system_template = original_template

            # Check if the attempt succeeded by running tests
            test_passed = self._check_tests()

            if test_passed:
                self.logger.info(f"Attempt {attempt + 1} succeeded!")
                return last_result
            else:
                self.logger.info(f"Attempt {attempt + 1} failed — generating reflection.")
                self._generate_reflection()

        return last_result

    def _check_tests(self) -> bool:
        """Run the test suite in the sandbox to check current patch."""
        try:
            result = self.env.execute({"command": "python -m pytest -x -q 2>&1 | tail -5"})
            output = result.get("output", "") if isinstance(result, dict) else str(result)
            return "passed" in output.lower() and "failed" not in output.lower()
        except Exception:
            return False

    def _generate_reflection(self) -> None:
        """Generate a verbal reflection on the failure."""
        # Collect recent observations as context for the reflection
        recent_output = ""
        for msg in self.messages[-3:]:
            content = msg.get("content", "")
            if content:
                recent_output += content[:1000] + "\n"

        prompt = (
            "You are reflecting on a failed coding attempt. "
            "Briefly explain what went wrong and what to try differently.\n\n"
            f"Recent output:\n{recent_output[:2000]}"
        )
        try:
            response = self.model.query([{"role": "user", "content": prompt}])
            reflection = response.get("content", "")
            cost = response.get("extra", {}).get("cost", 0.0)
            self.cost += cost
            self.n_calls += 1
            self.reflections.append(reflection[:500])
        except Exception as e:
            self.logger.warning(f"Reflection generation failed: {e}")
            self.reflections.append("Previous approach failed. Try a different strategy.")
