from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

from bagel.sandbox.command_runner import CommandResult, LocalSandbox, ResourceLimits


class DockerSandbox(LocalSandbox):
    """Docker-backed sandbox interface.

    It intentionally reuses LocalSandbox result schemas so runtime callers can
    swap backend implementations without changing event or feedback contracts.
    """

    def __init__(self, image: str = "python:3.11-slim", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.image = image

    def run_command(
        self,
        command: str,
        cwd: Path,
        timeout: int,
        logs_dir: Path | None = None,
        *,
        env_overrides: dict[str, str] | None = None,
        network_enabled: bool = False,
        resource_limits: ResourceLimits | None = None,
    ) -> CommandResult:
        network_flag = "" if network_enabled else "--network=none "
        docker_command = (
            f"docker run --rm {network_flag}"
            f"-v {shlex.quote(str(cwd.resolve()))}:/workspace "
            "-w /workspace "
            "-e PYTHONPYCACHEPREFIX=/workspace/.pycache_isolated "
            "-e XDG_CACHE_HOME=/workspace/.cache_isolated "
            f"{shlex.quote(self.image)} /bin/sh -lc {shlex.quote(command)}"
        )
        return super().run_command(
            docker_command,
            cwd,
            timeout=timeout,
            logs_dir=logs_dir,
            env_overrides=env_overrides,
            network_enabled=network_enabled,
            resource_limits=resource_limits,
        )
