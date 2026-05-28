from __future__ import annotations

from bagel.cli.chat.permissions import PermissionManager, PermissionMode


def test_permission_manager():
    # Build mode: reads allowed, writes ask
    pm_build = PermissionManager(PermissionMode.BUILD)
    assert pm_build.verify("view", {}) == "allow"
    assert pm_build.verify("str_replace", {}) == "ask"
    assert pm_build.verify("run_command", {}) == "ask"

    # Plan mode: writes denied
    pm_plan = PermissionManager(PermissionMode.PLAN)
    assert pm_plan.verify("view", {}) == "allow"
    assert pm_plan.verify("str_replace", {}) == "deny"
    assert pm_plan.verify("run_command", {}) == "deny"

    # Auto / Bypass mode: all allowed
    pm_auto = PermissionManager(PermissionMode.AUTO)
    assert pm_auto.verify("str_replace", {}) == "allow"
    assert pm_auto.verify("run_command", {}) == "allow"


def test_permission_glob_matching(tmp_path):
    # Custom glob rule matching a python file and command
    pm = PermissionManager(PermissionMode.BUILD)
    
    rules_file = tmp_path / "permissions.yaml"
    rules_file.write_text("""
rules:
  - tool: str_replace
    pattern: "**/*.py"
    action: allow
  - tool: run_command
    pattern: "python -m pytest*"
    action: allow
  - tool: run_command
    pattern: "rm *"
    action: deny
""", encoding="utf-8")
    
    pm.load_rules(rules_file)
    
    # 1. Test str_replace glob matching
    assert pm.verify("str_replace", {"path": "src/parser.py"}) == "allow"
    assert pm.verify("str_replace", {"path": "README.md"}) == "ask"
    
    # 2. Test run_command glob matching
    assert pm.verify("run_command", {"command": "python -m pytest -q"}) == "allow"
    assert pm.verify("run_command", {"command": "rm -rf /"}) == "deny"
    assert pm.verify("run_command", {"command": "ls -la"}) == "ask"

