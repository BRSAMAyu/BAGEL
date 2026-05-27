from __future__ import annotations

from pathlib import Path

from bagel.graph.fig_store import FIGStore
from bagel.schemas.base import StrictBaseModel, new_id, sha256_file


class GraphSnapshot(StrictBaseModel):
    snapshot_id: str
    graph_version: int
    path: Path
    sha256: str


def freeze_graph(fig: FIGStore, snapshots_dir: Path) -> GraphSnapshot:
    snapshot_id = new_id("snap")
    path = snapshots_dir / f"{snapshot_id}.json"
    fig.to_json_file(path)
    return GraphSnapshot(snapshot_id=snapshot_id, graph_version=fig.version, path=path, sha256=sha256_file(path))
