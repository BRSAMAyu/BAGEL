from __future__ import annotations

from typing import Any

from pydantic import Field

from bagel.schemas.base import StrictBaseModel


class UnifiedAttribution(StrictBaseModel):
    """Cross-surface provenance envelope used by platform/sandbox/model layers."""

    backend: str
    permission_profile: str | None = None
    network_policy: str | None = None
    retry: dict[str, Any] = Field(default_factory=dict)
    fallback: dict[str, Any] = Field(default_factory=dict)
    cost: dict[str, Any] = Field(default_factory=dict)
    terminal_reason: str = ""
    platform: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        if self.permission_profile is None:
            data.pop("permission_profile", None)
        if self.network_policy is None:
            data.pop("network_policy", None)
        return data


def build_sandbox_provenance(
    *,
    backend: str,
    permission_profile: str,
    network_enabled: bool,
    terminal_reason: str,
    platform_info: dict[str, Any],
    backend_available: bool = True,
    backend_reason: str = "",
    fallback_backend: str | None = None,
) -> dict[str, Any]:
    fallback_used = fallback_backend is not None and fallback_backend != backend
    return UnifiedAttribution(
        backend=backend,
        permission_profile=permission_profile,
        network_policy="enabled" if network_enabled else "blocked_external",
        fallback={
            "used": fallback_used,
            "backend": fallback_backend,
            "reason": backend_reason if fallback_used else "",
            "backend_available": backend_available,
        },
        terminal_reason=terminal_reason,
        platform=platform_info,
    ).to_dict()


def build_model_provenance(
    *,
    backend: str,
    model: str,
    terminal_reason: str,
    token_in: int,
    token_out: int,
    cost_usd: float,
    latency_ms: int,
    http_retries: int,
    schema_retries: int,
    fallback_used: bool = False,
    original_model: str | None = None,
) -> dict[str, Any]:
    return UnifiedAttribution(
        backend=backend,
        retry={
            "http_retries": http_retries,
            "schema_retries": schema_retries,
        },
        fallback={
            "used": fallback_used,
            "original_model": original_model,
            "active_model": model,
        },
        cost={
            "token_in": token_in,
            "token_out": token_out,
            "cost_usd": cost_usd,
            "latency_ms": latency_ms,
        },
        terminal_reason=terminal_reason,
    ).to_dict()

