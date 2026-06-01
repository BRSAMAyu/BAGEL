from __future__ import annotations

from bagel.platform import (
    PlatformAdapter,
    build_model_provenance,
    build_sandbox_provenance,
    collect_platform_info,
)
from bagel.platform import adapter as platform_adapter_mod


def test_collect_platform_info_has_unified_fields():
    info = collect_platform_info()
    assert info.family in {"windows", "darwin", "linux", "unknown"}
    assert info.default_shell
    assert info.path_separator
    assert isinstance(info.supports_process_tree_termination, bool)


def test_windows_adapter_declares_shell_and_utf8_capabilities(monkeypatch):
    monkeypatch.setattr(platform_adapter_mod._platform, "system", lambda: "Windows")
    monkeypatch.setattr(platform_adapter_mod._platform, "release", lambda: "11")
    monkeypatch.setattr(platform_adapter_mod._platform, "version", lambda: "10.0.26100")
    monkeypatch.setattr(platform_adapter_mod._platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(platform_adapter_mod._platform, "python_version", lambda: "3.12.3")
    monkeypatch.setattr(platform_adapter_mod, "_has_windows_job_objects", lambda: True)
    monkeypatch.setattr(
        platform_adapter_mod.shutil,
        "which",
        lambda name: f"C:/Windows/System32/{name}.exe" if name in {"cmd", "powershell", "pwsh"} else None,
    )

    info = collect_platform_info()
    adapter = PlatformAdapter(info)

    assert info.supports_cmd is True
    assert info.supports_powershell is True
    assert info.supports_pwsh is True
    assert info.supports_windows_job_objects is True
    assert adapter.normalize_path("repo/src/file.py") == "repo\\src\\file.py"
    assert adapter.wrap_opaque_command("echo hello").startswith("cmd /c ")


def test_unified_sandbox_provenance_fields():
    payload = build_sandbox_provenance(
        backend="local",
        permission_profile="workspace_write",
        network_enabled=False,
        terminal_reason="completed",
        platform_info={"family": "linux"},
    )
    assert payload["backend"] == "local"
    assert payload["permission_profile"] == "workspace_write"
    assert payload["network_policy"] == "blocked_external"
    assert payload["terminal_reason"] == "completed"


def test_unified_model_provenance_fields():
    payload = build_model_provenance(
        backend="openai_chat_completions",
        model="gpt-4o",
        terminal_reason="completed",
        token_in=10,
        token_out=5,
        cost_usd=0.001,
        latency_ms=123,
        http_retries=1,
        schema_retries=2,
        fallback_used=True,
        original_model="gpt-4o-mini",
    )
    assert payload["backend"] == "openai_chat_completions"
    assert payload["retry"]["http_retries"] == 1
    assert payload["retry"]["schema_retries"] == 2
    assert payload["fallback"]["used"] is True
    assert payload["cost"]["cost_usd"] == 0.001
    assert payload["terminal_reason"] == "completed"

