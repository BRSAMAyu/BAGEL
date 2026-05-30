import logging
from minisweagent.agents.default import DefaultAgent
from minisweagent import Environment, Model

class ReflexionAgent(DefaultAgent):
    """
    Standard Reflexion Baseline Agent.
    Implements multi-attempt verbal self-reflections over test failures,
    resetting the git workspace, and preserving API cost tracking.
    """
    def __init__(self, model: Model, env: Environment, **kwargs):
        super().__init__(model, env, **kwargs)
        self.reflections: list[str] = []
        self.logger = logging.getLogger("bagel.baselines.reflexion_baseline.agent")

    def run_reflexion_pipeline(self, task: str = "", max_attempts: int = 3, **kwargs) -> dict:
        """
        Coordinates the outer multi-attempt Reflexion loop.
        """
        last_result = {}
        for attempt in range(max_attempts):
            self.logger.info(f"Reflexion Attempt {attempt + 1}/{max_attempts} starting.")
            
            # Reset SUT workspace to clean state before starting the new attempt
            if attempt > 0:
                self.logger.info("Resetting sandbox environment to clean baseline.")
                self.env.execute({"command": "git reset --hard && git clean -fd"})
                
            # Compile reflections into system template
            self.messages = []
            system_prompt = self.config.system_template
            if self.reflections:
                system_prompt += "\n\n[Reflexion HISTORY] Review your past failed attempts and reflections:\n"
                for idx, ref in enumerate(self.reflections):
                    system_prompt += f"Attempt {idx+1} Reflection: {ref}\n"
                    
            self.messages = [
                self.model.format_message(role="system", content=self._render_template(system_prompt)),
                self.model.format_message(role="user", content=self._render_template(self.config.instance_template)),
            ]
            
            # Execute one complete agent attempt
            last_result = self.run_single_attempt()
            
            # Verify SUT test correctness to decide if attempt failed
            test_run = self.env.execute({"command": "pytest"})
            test_output = test_run.get("output", "")
            test_failed = test_run.get("returncode", 0) != 0 or "fail" in test_output.lower()
            
            if not test_failed:
                self.logger.info(f"Reflexion Attempt {attempt + 1} Succeeded! Tests passed.")
                break
            else:
                self.logger.warning(f"Reflexion Attempt {attempt + 1} Failed! Generating verbal reflection.")
                self._generate_reflection(test_output)
                
        return last_result

    def run_single_attempt(self) -> dict:
        """Runs the inner step loop until exit status is reached."""
        while True:
            try:
                self.step()
            except Exception as e:
                self.handle_uncaught_exception(e)
                raise
            if self.messages[-1].get("role") == "exit":
                break
        return self.messages[-1].get("extra", {})

    def _generate_reflection(self, test_output: str) -> None:
        """Generates reflection using model query and updates cost metrics."""
        prompt = (
            "Review the failing test output below. Reflect on why the previous changes failed. "
            "Explain exactly what is wrong and what needs to be changed next.\n"
            f"Test Output:\n{test_output[:1500]}"
        )
        self.n_calls += 1
        try:
            # Query LLM and update API cost
            response = self.model.query([{"role": "user", "content": prompt}])
            self.cost += response.get("extra", {}).get("cost", 0.0)
            reflection = response.get("content", "Reflect: Critical import boundaries failed.")
            self.reflections.append(reflection)
        except Exception as ref_err:
            self.logger.error(f"Reflection generation query failed: {ref_err}")
            self.reflections.append("Fallback: Refine coding path logic.")
