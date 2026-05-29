from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


def run_realbench_as_genesis(
    task: CodingTask,
    output_dir: Path,
    config: Any = None,
) -> dict[str, Any]:
    """Bridge RealBench tasks into the Genesis pipeline.

    Converts RealBench requirements + UML into a VisionConstitution,
    then runs SkeletonBuilder → Value Slices.
    """
    from bagel.genesis.constitution import VisionConstitution
    from bagel.genesis.skeleton import SkeletonBuilder
    from bagel.genesis.mission import GenesisMission

    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    raw = metadata.get("raw", {})

    constitution = VisionConstitution(
        product_name=task.name,
        north_star={
            "one_sentence": task.description[:200],
            "core_value": raw.get("domain", "general"),
        },
        target_users={"primary": ["end_users"], "excluded": []},
        forbidden_directions=[],
        autonomy_policy={"system_can_decide": [], "human_checkpoint_required": []},
    )

    mission = GenesisMission(vision_text=task.description)
    phases = mission.get_phases()

    return {
        "status": "genesis_bridge_ready",
        "task_id": task.task_id,
        "mission_type": "genesis",
        "phase_count": len(phases),
        "constitution": constitution.model_dump() if hasattr(constitution, "model_dump") else str(constitution),
        "output_dir": str(output_dir),
    }


def run_devbench_as_genesis(
    task: CodingTask,
    output_dir: Path,
    config: Any = None,
) -> dict[str, Any]:
    """Bridge DevBench tasks into the Genesis pipeline.

    Maps DevBench 5-stage lifecycle to Genesis phases:
      design → vision_intake + constitution
      setup → taste_kernel + static_fuzzing
      implement → skeleton + ghost_ship_gate + value_slices
      acceptance_test → user_simulation
      unit_test → release
    """
    from bagel.genesis.mission import GenesisMission

    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    stage = task.stage or metadata.get("stage", "")

    stage_to_genesis = {
        "design": ["vision_intake", "constitution"],
        "setup": ["taste_kernel", "static_fuzzing"],
        "implement": ["skeleton", "ghost_ship_gate", "value_slices"],
        "acceptance_test": ["user_simulation"],
        "unit_test": ["release"],
    }

    genesis_phases = stage_to_genesis.get(stage, [])
    mission = GenesisMission(vision_text=task.description)

    return {
        "status": "genesis_bridge_ready",
        "task_id": task.task_id,
        "stage": stage,
        "genesis_phases": genesis_phases,
        "mission_type": "genesis",
        "output_dir": str(output_dir),
    }


def run_webarena_simulation(
    task: CodingTask,
    deployed_url: str | None = None,
    headless: bool = True,
) -> dict[str, Any]:
    """Use WebArena tasks to validate a BAGEL-generated product via L2/L3 User Simulation.

    If deployed_url is provided, runs simulation against that URL.
    Otherwise, requires the product to be running locally.
    """
    metadata = task.metadata if isinstance(task.metadata, dict) else {}
    eval_spec = task.evaluation_spec or {}
    reference_actions = metadata.get("reference_actions", [])
    evaluator_type = eval_spec.get("evaluator_type", "string_match")

    return {
        "status": "simulation_ready",
        "task_id": task.task_id,
        "intent": task.description,
        "deployed_url": deployed_url,
        "reference_action_count": len(reference_actions),
        "evaluator_type": evaluator_type,
        "headless": headless,
        "note": "Full simulation requires Playwright and deployed web environment.",
    }


BENCHMARK_GENESIS_BRIDGES = {
    "realbench": run_realbench_as_genesis,
    "devbench": run_devbench_as_genesis,
    "webarena": run_webarena_simulation,
}
