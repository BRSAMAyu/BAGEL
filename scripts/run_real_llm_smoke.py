from __future__ import annotations

import argparse
import json
from pathlib import Path

from pydantic import BaseModel

from bagel.config.loader import load_config
from bagel.models.gateway import ChatMessage, ModelGateway


class SmokeResponse(BaseModel):
    status: str
    provider: str
    model: str


def run_check(config_path: Path, role: str) -> dict:
    cfg = load_config(config_path if config_path.exists() else None)
    role_config = cfg.models.get(role)
    if role_config is None:
        raise SystemExit(f"missing model role config: {role}")
    parsed, response = ModelGateway().complete_structured(
        role,
        role_config,
        [
            ChatMessage(role="system", content="Return schema-valid JSON only."),
            ChatMessage(
                role="user",
                content=f'Return {{"status":"ok","provider":"{role_config.provider}","model":"{role_config.model}"}}.',
            ),
        ],
        SmokeResponse,
    )
    return {
        "config": str(config_path),
        "role": role,
        "provider": role_config.provider,
        "model": role_config.model,
        "ok": True,
        "status": parsed.status,
        "token_in": response.token_in,
        "token_out": response.token_out,
        "cost_usd": response.cost_usd,
        "latency_ms": response.latency_ms,
        "prompt_hash": response.prompt_hash,
        "output_hash": response.output_hash,
    }


def run_check_safe(config_path: Path, role: str) -> dict:
    try:
        return run_check(config_path, role)
    except Exception as exc:
        provider = "unknown"
        model = "unknown"
        try:
            cfg = load_config(config_path if config_path.exists() else None)
            role_config = cfg.models.get(role)
            if role_config is not None:
                provider = role_config.provider
                model = role_config.model
        except Exception:
            pass
        return {
            "config": str(config_path),
            "role": role,
            "provider": provider,
            "model": model,
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc)[:500],
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run real provider connectivity checks without printing API keys.")
    parser.add_argument("--role", default="executor")
    parser.add_argument("--output", type=Path, default=Path("runs/real_llm_smoke.json"))
    parser.add_argument(
        "configs",
        nargs="*",
        type=Path,
        default=[
            Path("configs/minimax_executor.yaml"),
            Path("configs/glm_executor.yaml"),
            Path("configs/deepseek_executor.yaml"),
        ],
    )
    args = parser.parse_args()

    results = [run_check_safe(config, args.role) for config in args.configs]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = {"ok": all(item.get("ok") for item in results), "results": results}
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), **payload}, indent=2))
    if not payload["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
