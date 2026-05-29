from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestPlan:
    targeted_commands: list[str]
    regression_commands: list[str]
    full_command: str | None


class TestDiscovery:
    """Discovers likely targeted and full test commands."""

    def discover(self, root: Path, *, target_files: list[str] | None = None) -> TestPlan:
        target_files = target_files or []
        full = self._full_command(root)
        targeted: list[str] = []
        for rel in target_files:
            path = Path(rel)
            candidates = [
                root / "tests" / f"test_{path.name}",
                root / "test" / f"test_{path.name}",
                root / path.parent / "tests" / f"test_{path.name}",
            ]
            for candidate in candidates:
                if candidate.exists():
                    targeted.append(f"python -m pytest -q {candidate.relative_to(root)}")
        if not targeted and full:
            targeted = [full]
        return TestPlan(targeted_commands=targeted, regression_commands=[full] if full else [], full_command=full)

    def _full_command(self, root: Path) -> str | None:
        if any(path.is_dir() for path in [root / "tests", root / "test"]):
            return "python -m pytest -q"
        if (root / "package.json").exists():
            return "npm test"
        if (root / "Makefile").exists():
            text = (root / "Makefile").read_text(encoding="utf-8", errors="replace")
            if "\ntest:" in f"\n{text}":
                return "make test"
        return None
