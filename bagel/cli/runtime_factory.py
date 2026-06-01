from __future__ import annotations

from bagel.cli.chat.permissions import PermissionManager
from bagel.cli.config.settings import ConfigSubsystem
from pathlib import Path

from bagel.config.loader import BagelConfig, load_config
from bagel.runtime import BagelRuntime


def build_cli_runtime(
    *,
    model_name: str | None = None,
    permission_manager: PermissionManager | None = None,
    config_path: Path | None = None,
) -> tuple[BagelConfig, BagelRuntime]:
    """Create the exact BAGEL runtime used by CLI REPL and TUI surfaces."""
    cfg = load_config(config_path) if config_path is not None else ConfigSubsystem().load_config()
    if model_name and "executor" in cfg.models:
        cfg.models["executor"].model = model_name
        cfg.models["executor"].enabled = True
    return cfg, BagelRuntime(cfg, permission_manager)
