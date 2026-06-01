"""Windows-native sandbox compatibility contracts.

These tests run on any host by monkeypatching BAGEL's platform checks. They do
not claim strong Windows containment is finished; they prevent POSIX-only
assumptions from re-entering the command runner and diagnostics layer.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from bagel.sandbox.command_runner import CommandResult, LocalSandbox, ShellCommandTranslator
from bagel.sandbox import command_runner
from bagel.sandbox import doctor
from bagel.sandbox import lifecycle
from bagel.platform import collect_platform_info
from bagel.platform import adapter as platform_adapter_mod


def test_windows_shell_executables_are_allowed(monkeypatch):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    sandbox = LocalSandbox()
    sandbox._validate_command("cmd /c git status")
    sandbox._validate_command("pwsh -Command git status")


def test_windows_destructive_commands_are_denied(monkeypatch):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    sandbox = LocalSandbox()
    for command in ("del /q important.txt", "rmdir /s build", "format C:", "reg delete HKCU\\Software\\X"):
        try:
            sandbox._validate_command(command)
        except ValueError as exc:
            assert "blocked" in str(exc)
        else:
            raise AssertionError(f"expected command to be denied: {command}")


def test_windows_run_tests_wraps_opaque_test_command_with_cmd(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    sandbox = LocalSandbox()
    captured: dict[str, str] = {}

    def fake_run_command(command, cwd, timeout, logs_dir=None, **kwargs):
        captured["command"] = command
        return CommandResult(
            command=command,
            cwd=str(cwd),
            exit_code=1,
            stdout="",
            stderr="opaque test failed",
            duration_ms=1,
        )

    monkeypatch.setattr(sandbox, "run_command", fake_run_command)

    sandbox.run_tests("custom test identifier", tmp_path, tmp_path)

    assert captured["command"].startswith("cmd /c ")
    assert "bash -c" not in captured["command"]


def test_windows_translated_posix_file_commands_pass_validation(monkeypatch):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    sandbox = LocalSandbox()
    for command in ("cp src.txt dst.txt", "mv src.txt dst.txt", "mkdir -p build", "touch marker.txt"):
        translated = command_runner.ShellCommandTranslator.translate(command)
        sandbox._validate_command(translated)


def test_windows_shell_quoting_uses_cmd_style(monkeypatch):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    quoted = LocalSandbox._quote_shell_arg(r"C:\Users\A Project\patch.diff")

    assert quoted.startswith('"')
    assert quoted.endswith('"')
    assert "'" not in quoted


def test_windows_doctor_reports_native_capabilities(monkeypatch):
    monkeypatch.setattr(doctor.platform, "system", lambda: "Windows")
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"C:/Windows/System32/{name}.exe")

    capabilities = doctor.run_diagnostics()
    names = {cap.name for cap in capabilities}

    assert "windows_shells" in names
    assert "windows_restricted_token" in names
    assert "windows_long_paths" in names


def test_preferred_local_sandbox_type_has_windows_path(monkeypatch):
    monkeypatch.setattr(lifecycle.platform, "system", lambda: "Windows")
    monkeypatch.setattr(lifecycle, "has_windows_restricted_token", lambda: True)

    assert lifecycle.preferred_local_sandbox_type() == "windows_restricted_token"


def test_windows_shell_command_translation(monkeypatch):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")

    assert ShellCommandTranslator.translate("cp src.txt dest.txt") == "copy /Y src.txt dest.txt"
    assert ShellCommandTranslator.translate("mv src.txt dest.txt") == "move /Y src.txt dest.txt"
    assert ShellCommandTranslator.translate("mkdir -p foo/bar") == "mkdir foo\\bar"
    assert ShellCommandTranslator.translate("touch file.txt") == "type nul > file.txt"


def test_windows_platform_capability_declaration(monkeypatch):
    monkeypatch.setattr(platform_adapter_mod._platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        platform_adapter_mod.shutil,
        "which",
        lambda name: f"C:/Windows/System32/{name}.exe" if name in {"cmd", "powershell", "pwsh"} else None,
    )

    info = collect_platform_info()

    assert info.supports_cmd is True
    assert info.supports_powershell is True
    assert info.supports_pwsh is True
    assert isinstance(info.supports_utf8_console, bool)


def test_windows_required_backend_fail_closed(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")
    monkeypatch.setattr(lifecycle.platform, "system", lambda: "Windows")
    monkeypatch.setattr(lifecycle, "has_windows_restricted_token", lambda: False)

    sandbox = LocalSandbox(
        required_backend="windows_restricted_token",
        fail_closed_backend=True,
    )
    with pytest.raises(RuntimeError, match="required sandbox backend unavailable"):
        sandbox.run_command("python --version", tmp_path, timeout=5)


def test_windows_required_backend_unavailable_reports_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(command_runner.platform, "system", lambda: "Windows")
    monkeypatch.setattr(lifecycle.platform, "system", lambda: "Windows")
    monkeypatch.setattr(lifecycle, "has_windows_restricted_token", lambda: False)

    sandbox = LocalSandbox(
        required_backend="windows_restricted_token",
        fail_closed_backend=False,
    )
    result = sandbox.run_command("python --version", tmp_path, timeout=5)

    assert result.provenance["fallback"]["used"] is True
    assert result.provenance["fallback"]["backend"] == "windows_restricted_token"
    assert result.provenance["terminal_reason"] in {
        "backend_unavailable_fallback",
        "completed",
        "nonzero_exit",
    }


def test_unknown_required_backend_fail_closed(tmp_path: Path):
    sandbox = LocalSandbox(
        required_backend="not_a_real_backend",
        fail_closed_backend=True,
    )
    with pytest.raises(ValueError, match="unknown sandbox backend"):
        sandbox.run_command("python --version", tmp_path, timeout=5)
