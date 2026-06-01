from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from bagel.schemas.base import new_id
from bagel.schemas.task import RepoMetadata


@dataclass(frozen=True)
class Workspace:
    root: Path
    run_dir: Path
    snapshots_dir: Path
    logs_dir: Path
    shadow_graphs_dir: Path
    sandbox_logs_dir: Path
    probe_logs_dir: Path
    artifacts_dir: Path
    graph_snapshots_dir: Path
    prompts_dir: Path
    model_outputs_dir: Path
    initial_commit: str


class WorkspaceManager:
    def __init__(self, runs_dir: Path) -> None:
        self.runs_dir = runs_dir.resolve()

    def prepare(self, repo_path: Path, run_id: str, base_commit: str | None = None) -> Workspace:
        try:
            self.garbage_collect()
        except Exception:
            pass

        run_dir = self.runs_dir / run_id
        root = run_dir / "workspace"
        snapshots_dir = run_dir / "workspace_snapshots"
        logs_dir = run_dir / "logs"
        shadow_graphs_dir = run_dir / "shadow_graphs"
        sandbox_logs_dir = run_dir / "sandbox_logs"
        probe_logs_dir = run_dir / "probe_logs"
        artifacts_dir = run_dir / "artifacts"
        graph_snapshots_dir = run_dir / "graph_snapshots"
        prompts_dir = run_dir / "prompts"
        model_outputs_dir = run_dir / "model_outputs"
        for directory in [
            run_dir,
            snapshots_dir,
            logs_dir,
            shadow_graphs_dir,
            sandbox_logs_dir,
            probe_logs_dir,
            artifacts_dir,
            graph_snapshots_dir,
            prompts_dir,
            model_outputs_dir,
        ]:
            directory.mkdir(parents=True, exist_ok=True)
        if root.exists():
            shutil.rmtree(root)
        if (repo_path / ".git").exists():
            # Real git repo — use git clone --shared to avoid copying .git objects
            self._run_git(Path("."), [
                "clone", "--shared", str(repo_path.resolve()), str(root.resolve()),
            ], check=False)
            if base_commit:
                self._run_git(root, ["checkout", base_commit], check=False)
        else:
            ignore = shutil.ignore_patterns(
                ".git", "__pycache__", ".pytest_cache", ".venv", "runs",
                ".env", ".env.*", "*.pem", "*.key", "credentials.json",
                "secrets.yaml", "secrets.json", ".ssh", ".aws", ".npmrc",
                "node_modules",
            )
            shutil.copytree(repo_path, root, ignore=ignore)
        self._ensure_git(root)
        initial_commit = self.commit_snapshot(root, "bagel initial workspace")
        return Workspace(
            root=root,
            run_dir=run_dir,
            snapshots_dir=snapshots_dir,
            logs_dir=logs_dir,
            shadow_graphs_dir=shadow_graphs_dir,
            sandbox_logs_dir=sandbox_logs_dir,
            probe_logs_dir=probe_logs_dir,
            artifacts_dir=artifacts_dir,
            graph_snapshots_dir=graph_snapshots_dir,
            prompts_dir=prompts_dir,
            model_outputs_dir=model_outputs_dir,
            initial_commit=initial_commit,
        )

    def detect_metadata(self, workspace: Path) -> RepoMetadata:
        """Backward-compatible alias for :meth:`detect_repo_metadata`."""
        return self.detect_repo_metadata(workspace)

    def detect_repo_metadata(self, workspace_path: Path) -> RepoMetadata:
        """Auto-detect repo metadata: language, test commands, package manager, source roots, test roots."""
        language = self._detect_language(workspace_path)
        test_commands = self._detect_test_commands(workspace_path)
        package_manager = self._detect_package_manager(workspace_path)
        source_roots = self._detect_source_roots(workspace_path)
        test_roots = self._detect_test_roots(workspace_path)
        dependency_files = self._detect_dependency_files(workspace_path)
        return RepoMetadata(
            language=language,
            test_commands=test_commands,
            package_manager=package_manager,
            source_roots=source_roots,
            test_roots=test_roots,
            dependency_files=dependency_files,
        )

    # ------------------------------------------------------------------
    # Individual detection helpers
    # ------------------------------------------------------------------

    def _detect_language(self, workspace_path: Path) -> str:
        """Detect primary language by counting file extensions."""
        extension_map: dict[str, str] = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".jsx": "javascript",
            ".java": "java",
            ".go": "go",
            ".rs": "rust",
            ".rb": "ruby",
            ".cpp": "cpp",
            ".c": "c",
            ".cs": "csharp",
        }
        counts: dict[str, int] = {}
        for path in workspace_path.rglob("*"):
            if not path.is_file():
                continue
            lang = extension_map.get(path.suffix)
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
        if not counts:
            return "unknown"
        return max(counts, key=counts.get)  # type: ignore[arg-type]

    def _detect_test_commands(self, workspace_path: Path) -> list[str]:
        """Detect test commands from config files and Makefiles."""
        commands: list[str] = []

        # pytest.ini
        if (workspace_path / "pytest.ini").exists():
            commands.append("python -m pytest -q")

        # setup.cfg [tool:pytest]
        setup_cfg = workspace_path / "setup.cfg"
        if setup_cfg.exists():
            content = setup_cfg.read_text(encoding="utf-8")
            if "[tool:pytest]" in content:
                commands.append("python -m pytest -q")

        # pyproject.toml [tool.pytest]
        pyproject = workspace_path / "pyproject.toml"
        if pyproject.exists():
            content = pyproject.read_text(encoding="utf-8")
            if "[tool.pytest" in content:
                commands.append("python -m pytest -q")

        # tox.ini
        if (workspace_path / "tox.ini").exists():
            commands.append("python -m pytest -q")

        # Makefile test target
        makefile = workspace_path / "Makefile"
        if makefile.exists():
            content = makefile.read_text(encoding="utf-8")
            for line in content.splitlines():
                stripped = line.rstrip(":")
                if stripped.startswith("test") and stripped == "test":
                    commands.append("make test")
                    break

        # Fallback: if test directories exist, assume pytest
        if not commands:
            test_dirs = [
                d
                for pattern in ("tests", "test", "spec")
                for d in workspace_path.rglob(pattern)
                if d.is_dir()
            ]
            if test_dirs:
                commands.append("python -m pytest -q")

        return commands

    def _detect_package_manager(self, workspace_path: Path) -> str:
        """Detect package manager from lockfiles and config files."""
        if (workspace_path / "uv.lock").exists():
            return "uv"
        if (workspace_path / "poetry.lock").exists():
            return "poetry"
        if (workspace_path / "Pipfile").exists() or (workspace_path / "Pipfile.lock").exists():
            return "pipenv"
        if (workspace_path / "package.json").exists():
            return "npm"
        if (workspace_path / "pyproject.toml").exists():
            return "pip"
        if (workspace_path / "setup.py").exists():
            return "pip"
        if (workspace_path / "requirements.txt").exists():
            return "pip"
        return "unknown"

    def _detect_source_roots(self, workspace_path: Path) -> list[str]:
        """Detect source code root directories."""
        known_roots = ["src", "lib", "app", "pkg"]
        roots: list[str] = []
        for name in known_roots:
            candidate = workspace_path / name
            if candidate.is_dir():
                # Only include if it actually contains source files
                has_source = any(
                    p.is_file() and p.suffix in {".py", ".js", ".ts", ".go", ".rs"}
                    for p in candidate.rglob("*")
                )
                if has_source:
                    roots.append(name)
        if not roots:
            roots = ["."]
        return roots

    def _detect_test_roots(self, workspace_path: Path) -> list[str]:
        """Detect test directories."""
        known_test_dirs = ["tests", "test", "spec", "specs", "__tests__"]
        roots: list[str] = []
        for name in known_test_dirs:
            for match in workspace_path.rglob(name):
                if match.is_dir() and match.parent == workspace_path:
                    roots.append(name)
                    break
        if not roots:
            # Also check non-top-level
            for name in known_test_dirs:
                for match in workspace_path.rglob(name):
                    if match.is_dir():
                        roots.append(str(match.relative_to(workspace_path)))
                        break
        return roots

    def _detect_dependency_files(self, workspace_path: Path) -> list[str]:
        """Detect dependency manifest files."""
        filenames = [
            "requirements.txt",
            "requirements-dev.txt",
            "pyproject.toml",
            "setup.py",
            "setup.cfg",
            "Pipfile",
            "Pipfile.lock",
            "poetry.lock",
            "uv.lock",
            "package.json",
            "tox.ini",
        ]
        found: list[str] = []
        for name in filenames:
            for path in workspace_path.rglob(name):
                found.append(str(path.relative_to(workspace_path)))
        return found

    # ------------------------------------------------------------------
    # Dependency installation
    # ------------------------------------------------------------------

    def install_dependencies(
        self,
        workspace_path: Path,
        metadata: RepoMetadata | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Install project dependencies based on detected package manager.

        Returns the subprocess result from the install command.
        """
        if metadata is None:
            metadata = self.detect_repo_metadata(workspace_path)

        pm = metadata.package_manager

        if pm == "pip":
            req_file = workspace_path / "requirements.txt"
            if req_file.exists():
                return self._run_pip(f"install -r requirements.txt", workspace_path)
            pyproject = workspace_path / "pyproject.toml"
            setup_py = workspace_path / "setup.py"
            if pyproject.exists() or setup_py.exists():
                return self._run_pip("install -e .", workspace_path)

        elif pm == "pipenv":
            return self._run_cmd("pipenv install", workspace_path)

        elif pm == "poetry":
            return self._run_cmd("poetry install", workspace_path)

        elif pm == "uv":
            return self._run_cmd("uv pip install -e .", workspace_path)

        elif pm == "npm":
            return self._run_cmd("npm install", workspace_path)

        # Fallback: try pip install -e .
        pyproject = workspace_path / "pyproject.toml"
        setup_py = workspace_path / "setup.py"
        if pyproject.exists() or setup_py.exists():
            return self._run_pip("install -e .", workspace_path)

        # Nothing to install -- return a successful no-op result
        return subprocess.CompletedProcess(
            args=["echo", "No dependencies to install"],
            returncode=0,
            stdout="No dependencies to install",
            stderr="",
        )

    def detect_dependency_install_command(self, metadata: RepoMetadata) -> str | None:
        """Return the shell command string for installing dependencies, or *None*."""
        if "requirements.txt" in {Path(item).name for item in metadata.dependency_files}:
            return "python -m pip install -r requirements.txt"
        if "pyproject.toml" in {Path(item).name for item in metadata.dependency_files}:
            return "python -m pip install -e ."
        if "package.json" in {Path(item).name for item in metadata.dependency_files}:
            return "npm install"
        return None

    # ------------------------------------------------------------------
    # Run configuration persistence
    # ------------------------------------------------------------------

    def save_run_config(self, run_dir: Path, config: dict) -> None:
        """Save run configuration as config.yaml."""
        import yaml

        config_path = run_dir / "config.yaml"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            yaml.dump(config, default_flow_style=False),
            encoding="utf-8",
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _run_pip(self, args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        """Run a pip command via ``python -m pip``."""
        return self._run_cmd(f"python -m pip {args}", cwd)

    def _run_cmd(self, command: str, cwd: Path) -> subprocess.CompletedProcess[str]:
        """Run a shell command and return the completed process."""
        import shlex
        return subprocess.run(
            shlex.split(command),
            cwd=cwd,
            text=True,
            capture_output=True,
            timeout=300,
        )

    def commit_snapshot(self, workspace: Path, message: str) -> str:
        self._run_git(workspace, ["add", "-A"])
        result = self._run_git(workspace, ["commit", "--allow-empty", "-m", message], check=False)
        if result.returncode != 0 and "nothing to commit" not in result.stdout + result.stderr:
            raise RuntimeError(result.stderr)
        rev = self._run_git(workspace, ["rev-parse", "HEAD"])
        return rev.stdout.strip()

    def create_workspace_checkpoint(self, workspace: Path, label: str) -> str:
        return self.commit_snapshot(workspace, f"bagel checkpoint: {label}")

    def restore_checkpoint(self, workspace: Path, commit_hash: str) -> None:
        # Validate the commit hash exists in this repository before destructive reset
        result = self._run_git(workspace, ["cat-file", "-t", commit_hash], check=False)
        if result.returncode != 0 or "commit" not in (result.stdout or "").strip():
            raise ValueError(f"Invalid or unknown commit hash: {commit_hash}")
        self._run_git(workspace, ["reset", "--hard", commit_hash])
        self._run_git(workspace, ["clean", "-fd"])

    def create_shadow_workspace(self, workspace: Path, commit_hash: str, action_id: str) -> Path:
        shadow_root = (workspace.parent / "shadow_worktrees" / f"shadow_wt_{action_id}_{new_id('wt')}").resolve()
        shadow_root.parent.mkdir(parents=True, exist_ok=True)
        if shadow_root.exists():
            shutil.rmtree(shadow_root)
        result = self._run_git(workspace, ["worktree", "add", str(shadow_root), commit_hash], check=False)
        if result.returncode != 0:
            shutil.copytree(workspace, shadow_root, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", ".env", ".env.*"))
            self._run_git(shadow_root, ["init"], check=False)
        return shadow_root

    def create_shadow_branch(self, workspace: Path, task_id: str) -> Path:
        """Create an isolated shadow workspace on a temporary branch for Autopilot.

        Uses format-patch + am for merge (not git merge) to avoid branch pollution.
        """
        import time as _time
        ts = _time.time_ns()
        branch = f"agent/shadow-{task_id}-{ts}"
        shadow_path = workspace.parent / f".shadow-{task_id}"
        shadow_path.mkdir(parents=True, exist_ok=True)

        result = self._run_git(
            workspace,
            ["worktree", "add", str(shadow_path), "-b", branch],
            check=False,
        )
        if result.returncode != 0:
            # Fallback: copy excluding .git to prevent host state leak
            if shadow_path.exists():
                shutil.rmtree(shadow_path)
            ignore = shutil.ignore_patterns(
                ".git", "__pycache__", ".pytest_cache", ".venv", "venv",
                "runs", "node_modules", ".sandbox_containment",
                ".env", ".env.*", "*.pem", "*.key", "credentials.json",
                "secrets.yaml", "secrets.json", ".ssh", ".aws", ".npmrc",
            )
            shutil.copytree(workspace, shadow_path, ignore=ignore)
            self._run_git(shadow_path, ["init"], check=False)
            self._run_git(shadow_path, ["checkout", "-b", branch], check=False)
        return shadow_path

    def merge_shadow_branch(self, shadow_path: Path, main_workspace: Path, base_commit: str = "") -> tuple[bool, str]:
        """Merge shadow worktree changes back to main via format-patch + am.

        Captures ALL commits since base_commit, not just the last one.
        Returns (success, error_message).
        """
        # Get all commits since base (or all commits if no base)
        if base_commit:
            patch_result = self._run_git(
                shadow_path,
                ["format-patch", f"{base_commit}..HEAD", "--stdout"],
                check=False,
            )
        else:
            patch_result = self._run_git(
                shadow_path,
                ["format-patch", "-1", "HEAD", "--stdout"],
                check=False,
            )
        if patch_result.returncode != 0 or not patch_result.stdout.strip():
            # Empty diff — agent made no changes, that's OK
            self._run_git(main_workspace, ["worktree", "remove", str(shadow_path)], check=False)
            return True, ""

        am_result = self._run_git(
            main_workspace,
            ["am"],
            check=False,
            stdin_input=patch_result.stdout,
        )
        if am_result.returncode != 0:
            stderr = am_result.stderr or ""
            if "Patch is empty" in stderr:
                self._run_git(main_workspace, ["am", "--abort"], check=False)
                self._run_git(main_workspace, ["worktree", "remove", str(shadow_path)], check=False)
                return True, ""
            self._run_git(main_workspace, ["am", "--abort"], check=False)
            return False, f"Conflict detected during merge: {stderr[:500]}"

        # Cleanup shadow worktree and branch
        self._run_git(main_workspace, ["worktree", "remove", str(shadow_path)], check=False)
        return True, ""

    def _run_git(self, workspace: Path, args: list[str], check: bool = True, stdin_input: str | None = None) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", *args],
            cwd=workspace,
            text=True,
            capture_output=True,
            timeout=30,
            input=stdin_input,
        )
        if check and result.returncode != 0:
            raise RuntimeError(result.stderr)
        return result

    def final_diff(self, workspace: Path, base_ref: str = "HEAD") -> str:
        committed = ""
        if self._is_valid_ref(workspace, base_ref):
            try:
                committed = self._run_git(workspace, ["diff", f"{base_ref}..HEAD"]).stdout
            except RuntimeError:
                committed = ""
        else:
            try:
                committed = self._run_git(workspace, ["diff", "HEAD"]).stdout
            except RuntimeError:
                committed = ""
        try:
            uncommitted = self._run_git(workspace, ["diff", "HEAD"]).stdout
        except RuntimeError:
            uncommitted = ""
        return committed + uncommitted

    def _is_valid_ref(self, workspace: Path, ref: str) -> bool:
        if not ref:
            return False
        result = self._run_git(workspace, ["rev-parse", "--verify", ref], check=False)
        return result.returncode == 0 and bool(result.stdout.strip())

    def export_patch(self, workspace: Path, path: Path, base_ref: str = "HEAD") -> str:
        diff = self.final_diff(workspace, base_ref=base_ref)
        try:
            from bagel.sandbox.patch_utils import _filter_source_file_diffs

            diff = _filter_source_file_diffs(diff)
        except Exception:
            pass
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(diff, encoding="utf-8")
        return diff

    def _ensure_git(self, workspace: Path) -> None:
        gitignore = workspace / ".gitignore"
        existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
        required = (
            "\n__pycache__/\n.pytest_cache/\n.pytest_cache_isolated/\n"
            ".pycache_isolated/\n.cache_isolated/\n.pip_cache_isolated/\n"
            ".sandbox_containment/\n.sandbox_profiles/\nruns/\nshadow_worktrees/\n*.pyc\n"
        )
        if "__pycache__/" not in existing:
            gitignore.write_text(existing.rstrip() + required, encoding="utf-8")
        if not (workspace / ".git").exists():
            self._run_git(workspace, ["init"])
            self._run_git(workspace, ["config", "user.email", "bagel@example.local"])
            self._run_git(workspace, ["config", "user.name", "BAGEL Runtime"])

    def garbage_collect(self, max_age_seconds: int = 3600) -> None:
        """Scan runs_dir and clean up abandoned/completed run workspaces and shadow worktrees.

        This avoids disk exhaustion from interrupted or completed runs while
        remaining safe for concurrent runs.
        """
        import time
        now = time.time()
        
        if not self.runs_dir.exists():
            return
            
        for run_dir in self.runs_dir.iterdir():
            if not run_dir.is_dir():
                continue
                
            # If it has workspace or shadow_worktrees, it's a sandbox run directory
            has_workspace = (run_dir / "workspace").exists()
            has_shadow = (run_dir / "shadow_worktrees").exists()
            if not (has_workspace or has_shadow):
                continue
                
            # If the run has finished, we can clean up its workspaces
            finished_indicators = ["metrics.json", "final.patch", "error.txt", "external_cli_logs"]
            has_finished = any((run_dir / ind).exists() for ind in finished_indicators)
            
            # Or if the directory is older than max_age_seconds
            is_old = False
            try:
                mtime = run_dir.stat().st_mtime
                if now - mtime > max_age_seconds:
                    is_old = True
            except OSError:
                pass
                
            if has_finished or is_old:
                # Safe to clean up workspace and shadow_worktrees
                for sub in ["workspace", "shadow_worktrees"]:
                    target = run_dir / sub
                    if target.exists():
                        try:
                            if target.is_dir():
                                shutil.rmtree(target)
                            else:
                                target.unlink()
                        except Exception:
                            pass
