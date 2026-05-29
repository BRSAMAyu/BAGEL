"""Value Slice — user-value-closed slices decomposed into CodingTasks.

A Value Slice is a unit of user-facing value delivery, not a feature list.
Each slice is decomposed into CodingTasks for execution by BagelRuntime.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class ValueSlice(StrictBaseModel):
    """A user-value-closed unit of product functionality."""
    id: str = Field(default_factory=lambda: new_id("slice"))
    name: str = ""
    user_goal: str = ""          # What the user accomplishes with this slice
    priority: int = 1            # 1=highest (P0), 2=P1, 3=P2
    includes: list[str] = Field(default_factory=list)  # features within this slice
    status: Literal["pending", "running", "completed", "failed"] = "pending"
    completed_items: list[str] = Field(default_factory=list)
    failed_items: list[str] = Field(default_factory=list)
    coding_task_ids: list[str] = Field(default_factory=list)
    completed_at: float = 0.0
    error_message: str = ""

    def decompose_to_coding_tasks(self) -> list[dict]:
        """Decompose this slice into CodingTask-compatible dicts.

        Each 'includes' item becomes a coding task.
        Returns list of dicts that can be passed to BagelRuntime.
        """
        tasks = []
        for feature in self.includes:
            task_id = f"{self.id}:{feature}"
            tasks.append({
                "task_id": task_id,
                "name": f"{self.name}: {feature}",
                "genesis_slice_id": self.id,
                "genesis_slice_name": self.name,
                "description": f"Implement {feature} for slice {self.id}: {self.user_goal}",
                "status": "pending",
            })
            self.coding_task_ids.append(task_id)
        return tasks

    def is_complete(self) -> bool:
        return self.status == "completed"

    def mark_complete(self) -> None:
        self.status = "completed"
        import time
        self.completed_at = time.time()

    def mark_failed(self, error: str) -> None:
        self.status = "failed"
        self.error_message = error


class SliceManifest(StrictBaseModel):
    """Manifest of all Value Slices for a Genesis mission."""
    slices: list[ValueSlice] = Field(default_factory=list)
    manifest_version: str = "1.0"

    def get_by_priority(self) -> list[ValueSlice]:
        return sorted(self.slices, key=lambda s: s.priority)

    def pending_slices(self) -> list[ValueSlice]:
        return [s for s in self.slices if s.status == "pending"]

    def running_slices(self) -> list[ValueSlice]:
        return [s for s in self.slices if s.status == "running"]

    def completed_slices(self) -> list[ValueSlice]:
        return [s for s in self.slices if s.status == "completed"]


def load_slices_from_manifest(bagel_dir: Path) -> list[ValueSlice]:
    """Load Value Slices from .bagel/slices_manifest.json."""
    manifest_path = bagel_dir / "slices_manifest.json"
    if not manifest_path.exists():
        return []
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [ValueSlice.model_validate(s) for s in data.get("slices", [])]


def save_slices_manifest(bagel_dir: Path, slices: list[ValueSlice]) -> None:
    """Save Value Slices to .bagel/slices_manifest.json."""
    manifest_path = bagel_dir / "slices_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = SliceManifest(slices=slices)
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")


def create_slices_from_spec(spec: dict) -> list[ValueSlice]:
    """Create Value Slices from a specification dict.

    Example spec:
        {
            "slices": [
                {"id": "VS-001", "name": "First Reflection Loop",
                 "user_goal": "User completes first input and gets structured feedback",
                 "priority": 1, "includes": ["input_ui", "ai_extraction", "reflection_card"]},
            ]
        }
    """
    slices = []
    for s in spec.get("slices", []):
        slices.append(ValueSlice.model_validate(s))
    return slices


def scaffold_default_slices(product_type: str = "web_app") -> list[ValueSlice]:
    """Scaffold a default set of slices based on product type."""
    if product_type == "cli_tool":
        return [
            ValueSlice.model_validate({"id": "VS-001", "name": "CLI Entry Point", "priority": 1,
                      "user_goal": "User runs the CLI and sees the help output",
                      "includes": ["cli_entry", "help_command", "error_handling"]}),
            ValueSlice.model_validate({"id": "VS-002", "name": "Core Command", "priority": 1,
                      "user_goal": "Core command executes successfully",
                      "includes": ["core_command", "config_loading", "output_rendering"]}),
        ]
    else:
        return [
            ValueSlice.model_validate({"id": "VS-001", "name": "Project Setup", "priority": 1,
                      "user_goal": "Project scaffolds successfully",
                      "includes": ["project_init", "dependency_install", "dev_server"]}),
            ValueSlice.model_validate({"id": "VS-002", "name": "Core Feature", "priority": 1,
                      "user_goal": "Core user workflow completes end-to-end",
                      "includes": ["data_model", "api_routes", "frontend_ui", "tests"]}),
        ]