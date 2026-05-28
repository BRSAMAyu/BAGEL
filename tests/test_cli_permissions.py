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
