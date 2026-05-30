from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.schemas.task import CodingTask


class WebArenaAdapter(BaseAdapter):
    """Adapter for WebArena: end-to-end web interaction validation.

    This adapter is designed for L2/L3 User Simulation validation.
    It does not produce code patches but validates product usability.
    """

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = run_dir / "webarena"
        workspace.mkdir(parents=True, exist_ok=True)

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        eval_spec = task.evaluation_spec or {}
        required_sites = eval_spec.get("required_sites", {})

        env_file = workspace / ".env"
        env_lines = [f"{k}={v}" for k, v in required_sites.items()]
        env_file.write_text("\n".join(env_lines), encoding="utf-8")

        config_file = workspace / "webarena_config.json"
        import json
        config_file.write_text(json.dumps({
            "task_id": task.task_id,
            "intent": task.description,
            "sites": metadata.get("sites", []),
            "evaluator_type": eval_spec.get("evaluator_type", "string_match"),
            "eval_info": eval_spec.get("eval_info", {}),
            "reference_actions": metadata.get("reference_actions", []),
        }, indent=2), encoding="utf-8")

        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        eval_spec = task.evaluation_spec or {}
        evaluator_type = eval_spec.get("evaluator_type", "string_match")
        eval_info = eval_spec.get("eval_info", {})

        try:
            simulation_result = self._run_simulation(workspace, task)
        except NotImplementedError:
            return {
                "resolved": False,
                "patch": "",
                "metrics": {
                    "end_to_end_success": False,
                    "steps_completed": 0,
                    "steps_total": 0,
                    "dead_ends": 0,
                    "evaluator_type": evaluator_type,
                    "task_type": "web_navigation",
                    "simulation_status": "not_implemented",
                },
            }

        return {
            "resolved": simulation_result["success"],
            "patch": "",
            "metrics": {
                "end_to_end_success": simulation_result["success"],
                "steps_completed": simulation_result.get("steps_completed", 0),
                "steps_total": simulation_result.get("steps_total", 0),
                "dead_ends": simulation_result.get("dead_ends", 0),
                "evaluator_type": evaluator_type,
                "task_type": "web_navigation",
            },
        }

    def _run_simulation(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        raise NotImplementedError(
            "WebArena simulation requires external browser automation infrastructure "
            "(Playwright + WebArena environment). Use `bagel genesis benchmarks run-webarena-simulation` "
            "for full validation when the WebArena Docker environment is available."
        )
