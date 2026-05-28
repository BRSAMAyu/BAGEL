from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from bagel.schemas.task import CodingTask


class BaseAdapter(ABC):
    """Abstract base adapter class for orchestrating coding benchmark platforms."""

    @abstractmethod
    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        """Clones, installs and prepares a clean sandbox workspace for execution.

        Returns
        -------
        Path: The absolute path of the setup workspace.
        """
        pass

    @abstractmethod
    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        """Extracts diffs, evaluates outcomes, and returns structured result data.

        Returns
        -------
        dict with success status and evaluation metrics.
        """
        pass
