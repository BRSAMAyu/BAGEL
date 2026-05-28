from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.schemas.task import CodingTask


class SWEBenchMultimodalAdapter(SWEBenchAdapter):
    """Adapter for SWE-bench Multimodal: extends SWE-bench with visual context."""

    def setup_workspace(self, task: CodingTask, run_dir: Path) -> Path:
        workspace = super().setup_workspace(task, run_dir)

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        visual_elements = metadata.get("visual_elements") or []

        if visual_elements:
            vis_dir = workspace / ".bagel" / "visual_context"
            vis_dir.mkdir(parents=True, exist_ok=True)
            manifest = []
            for i, elem in enumerate(visual_elements):
                url = elem.get("image_url") or elem.get("url") or ""
                caption = elem.get("caption") or ""
                elem_type = elem.get("element_type") or "screenshot"
                entry = {"index": i, "url": url, "caption": caption, "element_type": elem_type}

                src = Path(url)
                if src.exists():
                    target = vis_dir / f"{i}_{src.name}"
                    import shutil
                    shutil.copy2(src, target)
                    entry["local_path"] = str(target)

                manifest.append(entry)

            (vis_dir / "manifest.json").write_text(
                json.dumps(manifest, indent=2), encoding="utf-8"
            )

        return workspace

    def extract_result(self, workspace: Path, task: CodingTask) -> dict[str, Any]:
        result = super().extract_result(workspace, task)

        visual_context_used = False
        vis_manifest = workspace / ".bagel" / "visual_context" / "manifest.json"
        if vis_manifest.exists():
            try:
                diff_result = subprocess.run(
                    ["git", "diff", "HEAD"], cwd=workspace,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                )
                patch = diff_result.stdout or ""
                manifest = json.loads(vis_manifest.read_text(encoding="utf-8"))
                for entry in manifest:
                    if entry.get("caption", "").lower() in patch.lower():
                        visual_context_used = True
                        break
            except Exception:
                pass

        result["metrics"]["visual_context_used"] = visual_context_used
        return result
