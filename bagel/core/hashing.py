from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from bagel.schemas.base import canonical_json, sha256_text as _base_sha256_text


def hash_text(text: str) -> str:
    return _base_sha256_text(text)


def hash_json(data: Any) -> str:
    return _base_sha256_text(canonical_json(data))


def sha256_text(text: str) -> str:
    """Hash a text string with SHA-256."""
    return hashlib.sha256(text.encode()).hexdigest()


def sha256_json(obj: dict) -> str:
    """Hash a JSON-serializable dict with SHA-256 (deterministic key ordering)."""
    return sha256_text(json.dumps(obj, sort_keys=True, ensure_ascii=False))


def sha256_file(path: str | Path) -> str:
    """Hash file contents with SHA-256."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()
