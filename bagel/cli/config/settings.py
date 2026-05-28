from __future__ import annotations
import os
import yaml
from pathlib import Path
from typing import Any
from bagel.config.loader import BagelConfig


class ConfigSubsystem:
    """Subsystem managing user global, project local, and local config layers."""

    def __init__(self, workspace_dir: Path | None = None) -> None:
        self.workspace_dir = workspace_dir or Path.cwd()
        self.global_config_path = Path.home() / ".config" / "bagel" / "bagel.yaml"
        self.project_config_path = self.workspace_dir / ".bagel" / "config.yaml"
        self.project_local_config_path = self.workspace_dir / ".bagel" / "config.local.yaml"

    def get_config_path(self, scope: str = "global") -> Path:
        if scope == "project":
            return self.project_config_path
        if scope == "local":
            return self.project_local_config_path
        return self.global_config_path

    def load_merged_dict(self) -> dict[str, Any]:
        """Loads and merges all active configuration layers (global, project, local)."""
        merged = {}

        # 1. Global config
        if self.global_config_path.exists():
            try:
                data = yaml.safe_load(self.global_config_path.read_text(encoding="utf-8")) or {}
                self._deep_merge(merged, data)
            except Exception:
                pass

        # 2. Project config
        if self.project_config_path.exists():
            try:
                data = yaml.safe_load(self.project_config_path.read_text(encoding="utf-8")) or {}
                self._deep_merge(merged, data)
            except Exception:
                pass

        # 3. Local project config
        if self.project_local_config_path.exists():
            try:
                data = yaml.safe_load(self.project_local_config_path.read_text(encoding="utf-8")) or {}
                self._deep_merge(merged, data)
            except Exception:
                pass

        return merged

    def load_config(self) -> BagelConfig:
        """Returns Pydantic BagelConfig object with merged configs applied."""
        merged_dict = self.load_merged_dict()
        return BagelConfig.model_validate(merged_dict)

    def save_config(self, data: dict[str, Any], scope: str = "global") -> None:
        path = self.get_config_path(scope)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, sort_keys=True), encoding="utf-8")

    def get_key(self, dotted_key: str) -> Any:
        merged = self.load_merged_dict()
        parts = dotted_key.split(".")
        current = merged
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None
        return current

    def set_key(self, dotted_key: str, value: Any, scope: str = "global") -> None:
        """Sets a key in a specific configuration file (e.g. models.executor.model)."""
        path = self.get_config_path(scope)
        existing = {}
        if path.exists():
            try:
                existing = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception:
                pass

        parts = dotted_key.split(".")
        current = existing
        for i, part in enumerate(parts[:-1]):
            if part not in current or not isinstance(current[part], dict):
                current[part] = {}
            current = current[part]

        # Convert simple types if possible
        if str(value).lower() == "true":
            value = True
        elif str(value).lower() == "false":
            value = False
        elif str(value).isdigit():
            value = int(value)
        else:
            try:
                value = float(value)
            except ValueError:
                pass

        current[parts[-1]] = value
        self.save_config(existing, scope)

    def _deep_merge(self, base: dict[str, Any], update: dict[str, Any]) -> None:
        for k, v in update.items():
            if isinstance(v, dict) and k in base and isinstance(base[k], dict):
                self._deep_merge(base[k], v)
            else:
                base[k] = v
