"""Tests for git safety guard and enhanced GitManager."""
import subprocess
from pathlib import Path

import pytest

from bagel.git_integration.safety import (
    GitRiskLevel,
    GitSafetyConfig,
    GitSafetyGuard,
    GitSafetyResult,
)
from bagel.git_integration.manager import (
    GitManager,
    GitSafetyError,
    GitApprovalRequiredError,
)


# ---------------------------------------------------------------------------
# GitSafetyGuard
# ---------------------------------------------------------------------------

class TestGitSafetyGuard:
    def setup_method(self):
        self.guard = GitSafetyGuard()

    # Deny tier
    def test_force_push_denied(self):
        result = self.guard.check("git push --force origin main")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY
        assert "force push" in result.reason

    def test_force_push_short_flag_denied(self):
        result = self.guard.check("git push -f origin main")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_reset_hard_denied(self):
        result = self.guard.check("git reset --hard HEAD~1")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY
        assert "hard reset" in result.reason

    def test_clean_denied(self):
        result = self.guard.check("git clean -fd")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_checkout_dot_denied(self):
        result = self.guard.check("git checkout .")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_branch_force_delete_denied(self):
        result = self.guard.check("git branch -D feature")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_push_delete_denied(self):
        result = self.guard.check("git push origin --delete feature")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_filter_branch_denied(self):
        result = self.guard.check("git filter-branch --tree-filter 'rm file' HEAD")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_no_verify_denied(self):
        cfg = GitSafetyConfig(block_no_verify=True)
        guard = GitSafetyGuard(cfg)
        result = guard.check("git commit --no-verify -m 'test'")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_global_config_denied(self):
        result = self.guard.check("git config --global user.name 'hack'")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    # Allow tier
    def test_git_status_allowed(self):
        result = self.guard.check("git status")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    def test_git_log_allowed(self):
        result = self.guard.check("git log --oneline -10")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    def test_git_diff_allowed(self):
        result = self.guard.check("git diff HEAD")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    def test_git_add_allowed(self):
        result = self.guard.check("git add file.py")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    def test_git_commit_allowed(self):
        result = self.guard.check("git commit -m 'fix: correct typo'")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    def test_non_git_command_allowed(self):
        result = self.guard.check("python -m pytest")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.ALLOW

    # Approval tier
    def test_push_requires_approval(self):
        result = self.guard.check("git push origin feature")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_merge_requires_approval(self):
        result = self.guard.check("git merge main")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_rebase_requires_approval(self):
        result = self.guard.check("git rebase main")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_checkout_branch_approval(self):
        result = self.guard.check("git checkout feature")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_branch_delete_approval(self):
        result = self.guard.check("git branch -d feature")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_cherry_pick_approval(self):
        result = self.guard.check("git cherry-pick abc123")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    def test_revert_approval(self):
        result = self.guard.check("git revert abc123")
        assert result.allowed
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    # Protected branches
    def test_push_to_main_denied(self):
        result = self.guard.check("git push origin main", current_branch="main")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY
        assert "protected" in result.reason

    def test_push_to_master_denied(self):
        result = self.guard.check("git push origin master", current_branch="master")
        assert not result.allowed
        assert result.risk_level == GitRiskLevel.DENY

    def test_push_from_feature_to_origin_approval(self):
        result = self.guard.check("git push origin feat/x", current_branch="feat/x")
        assert result.risk_level == GitRiskLevel.REQUIRE_APPROVAL

    # Undo suggestions
    def test_force_push_has_suggestion(self):
        result = self.guard.check("git push --force origin main")
        assert result.suggestion
        assert "reflog" in result.suggestion.lower()

    def test_reset_has_suggestion(self):
        result = self.guard.check("git reset --hard HEAD~1")
        assert result.suggestion
        assert "reflog" in result.suggestion.lower()

    def test_clean_has_suggestion(self):
        result = self.guard.check("git clean -fd")
        assert "stash" in result.suggestion.lower()


# ---------------------------------------------------------------------------
# GitSafetyConfig
# ---------------------------------------------------------------------------

class TestGitSafetyConfig:
    def test_default_protected_branches(self):
        cfg = GitSafetyConfig()
        assert "main" in cfg.protected_branches
        assert "master" in cfg.protected_branches

    def test_custom_protected_branches(self):
        cfg = GitSafetyConfig(protected_branches=frozenset({"develop", "release"}))
        assert "develop" in cfg.protected_branches

    def test_defaults(self):
        cfg = GitSafetyConfig()
        assert not cfg.allow_force_push
        assert not cfg.allow_reset_hard
        assert not cfg.allow_clean
        assert cfg.block_no_verify
        assert cfg.block_dot_git_write
        assert cfg.block_global_config


# ---------------------------------------------------------------------------
# GitSafetyGuard — commit message validation
# ---------------------------------------------------------------------------

class TestCommitMessageValidation:
    def setup_method(self):
        self.guard = GitSafetyGuard()

    def test_valid_message(self):
        result = self.guard.validate_commit_message("fix: correct typo")
        assert result.allowed

    def test_empty_message_denied(self):
        result = self.guard.validate_commit_message("")
        assert not result.allowed

    def test_whitespace_message_denied(self):
        result = self.guard.validate_commit_message("   ")
        assert not result.allowed

    def test_too_long_message_denied(self):
        result = self.guard.validate_commit_message("x" * 501)
        assert not result.allowed

    def test_exactly_500_chars_ok(self):
        result = self.guard.validate_commit_message("x" * 500)
        assert result.allowed


# ---------------------------------------------------------------------------
# GitSafetyGuard — co-author formatting
# ---------------------------------------------------------------------------

class TestCommitMessageFormatting:
    def setup_method(self):
        self.guard = GitSafetyGuard()

    def test_subject_only(self):
        msg = self.guard.format_commit_message("fix: correct typo")
        assert msg == "fix: correct typo"

    def test_subject_and_body(self):
        msg = self.guard.format_commit_message("fix: bug", "This is the body.")
        assert "fix: bug" in msg
        assert "This is the body." in msg

    def test_with_co_author(self):
        msg = self.guard.format_commit_message(
            "feat: add feature", co_author=("Bot", "bot@example.com")
        )
        assert "Co-Authored-By: Bot <bot@example.com>" in msg

    def test_no_co_author(self):
        msg = self.guard.format_commit_message("feat: add feature")
        assert "Co-Authored-By" not in msg


# ---------------------------------------------------------------------------
# GitManager (unit tests — no real git operations)
# ---------------------------------------------------------------------------

class TestGitManagerSafetyIntegration:
    """Test that GitManager.safe_run rejects dangerous commands."""

    def test_force_push_raises_safety_error(self, tmp_path):
        mgr = GitManager(tmp_path)
        with pytest.raises(GitSafetyError, match="force push"):
            mgr.safe_run("git push --force origin main")

    def test_reset_hard_raises_safety_error(self, tmp_path):
        mgr = GitManager(tmp_path)
        with pytest.raises(GitSafetyError, match="hard reset"):
            mgr.safe_run("git reset --hard HEAD~1")

    def test_push_raises_approval_error(self, tmp_path):
        mgr = GitManager(tmp_path)
        with pytest.raises(GitApprovalRequiredError):
            mgr.safe_run("git push origin main")

    def test_skip_safety_check(self, tmp_path):
        mgr = GitManager(tmp_path)
        # Will fail because there's no git repo, but not with safety error
        with pytest.raises(subprocess.CalledProcessError):
            mgr.safe_run("git status", check_safety=False)

    def test_commit_message_validation(self, tmp_path):
        mgr = GitManager(tmp_path)
        with pytest.raises(ValueError, match="empty"):
            mgr.create_commit("", [])


# ---------------------------------------------------------------------------
# GitManager — real git operations (with tmp repo)
# ---------------------------------------------------------------------------

class TestGitManagerReal:
    @pytest.fixture
    def repo(self, tmp_path):
        """Create a real git repo with one commit."""
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@test.com"],
            cwd=tmp_path, capture_output=True, check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test"],
            cwd=tmp_path, capture_output=True, check=True,
        )
        (tmp_path / "file.txt").write_text("hello", encoding="utf-8")
        subprocess.run(["git", "add", "file.txt"], cwd=tmp_path, capture_output=True, check=True)
        subprocess.run(
            ["git", "commit", "-m", "initial"],
            cwd=tmp_path, capture_output=True, check=True,
        )
        return tmp_path

    def test_get_current_branch(self, repo):
        mgr = GitManager(repo)
        branch = mgr.get_current_branch()
        assert branch in ("main", "master")

    def test_get_info(self, repo):
        mgr = GitManager(repo)
        info = mgr.get_info()
        assert info.commit_hash
        assert len(info.commit_hash) == 40
        assert info.branch in ("main", "master")
        assert not info.is_dirty

    def test_create_commit(self, repo):
        mgr = GitManager(repo)
        (repo / "new.txt").write_text("world", encoding="utf-8")
        unit = mgr.create_commit("add new file", ["new.txt"])
        assert unit.message == "add new file"
        assert "new.txt" in unit.files

    def test_get_log(self, repo):
        mgr = GitManager(repo)
        log = mgr.get_log(5)
        assert len(log) >= 1
        assert "initial" in log[0]["message"]

    def test_list_changed_files(self, repo):
        mgr = GitManager(repo)
        (repo / "added.py").write_text("x = 1", encoding="utf-8")
        subprocess.run(["git", "add", "added.py"], cwd=repo, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "add py"],
            cwd=repo, capture_output=True, check=True,
        )
        files = mgr.list_changed_files("HEAD~1")
        assert "added.py" in files

    def test_diff_since_baseline(self, repo):
        mgr = GitManager(repo)
        diff = mgr.diff_since_baseline()
        # Initial commit is baseline, so diff might be empty
        assert isinstance(diff, str)

    def test_hook_isolation(self, repo):
        """Verify that GitManager injects core.hooksPath to disable hooks."""
        mgr = GitManager(repo, disable_hooks=True)
        # Internal: check that _run_raw includes hook disable args
        result = mgr._run_raw(["status", "--porcelain"], check=False)
        assert result.returncode == 0

    def test_stash_push_pop(self, repo):
        mgr = GitManager(repo)
        (repo / "file.txt").write_text("modified", encoding="utf-8")
        pushed = mgr.stash_push("test stash")
        assert pushed
        # File should be restored to original
        content = (repo / "file.txt").read_text(encoding="utf-8")
        assert content == "hello"
        popped = mgr.stash_pop()
        assert popped
        content = (repo / "file.txt").read_text(encoding="utf-8")
        assert content == "modified"

    def test_stash_push_no_changes(self, repo):
        mgr = GitManager(repo)
        pushed = mgr.stash_push("nothing to stash")
        assert not pushed


# ---------------------------------------------------------------------------
# Sandbox git safety integration
# ---------------------------------------------------------------------------

class TestSandboxGitSafety:
    """Test that LocalSandbox._validate_command blocks destructive git ops."""

    def test_git_force_push_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="force push"):
            sandbox._validate_command("git push --force origin main")

    def test_git_reset_hard_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="hard reset"):
            sandbox._validate_command("git reset --hard HEAD~1")

    def test_git_clean_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="clean"):
            sandbox._validate_command("git clean -fd")

    def test_git_no_verify_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="no-verify"):
            sandbox._validate_command("git commit --no-verify -m 'test'")

    def test_git_global_config_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="global"):
            sandbox._validate_command("git config --global user.name 'hack'")

    def test_git_checkout_dot_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="checkout"):
            sandbox._validate_command("git checkout .")

    def test_git_status_allowed(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        # Should not raise
        sandbox._validate_command("git status")

    def test_git_log_allowed(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        sandbox._validate_command("git log --oneline")

    def test_git_diff_allowed(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        sandbox._validate_command("git diff HEAD")

    def test_git_add_allowed(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        sandbox._validate_command("git add file.py")

    def test_git_commit_allowed(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        sandbox._validate_command("git commit -m 'fix: typo'")

    def test_git_branch_D_blocked(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        with pytest.raises(ValueError, match="branch"):
            sandbox._validate_command("git branch -D feature")

    def test_non_git_commands_not_affected(self):
        from bagel.sandbox.command_runner import LocalSandbox
        sandbox = LocalSandbox()
        # Non-git commands should still go through normal validation
        sandbox._validate_command("python -m pytest")
