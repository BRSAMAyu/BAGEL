from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class ChatMessageItem(BaseModel):
    role: str
    content: str
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class Session(BaseModel):
    session_id: str
    title: str
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
    messages: list[ChatMessageItem] = Field(default_factory=list)
    cost_usd: float = 0.0
    token_usage: dict[str, int] = Field(default_factory=dict)
    workspace_path: str


class SessionStore:
    """Handles saving, loading, and listing active CLI chat sessions."""

    def __init__(self, store_dir: Path | None = None) -> None:
        self.store_dir = store_dir or Path.home() / ".local" / "share" / "bagel" / "sessions"
        self.store_dir.mkdir(parents=True, exist_ok=True)

    def _file_path(self, session_id: str) -> Path:
        return self.store_dir / f"{session_id}.json"

    def save(self, session: Session) -> None:
        path = self._file_path(session.session_id)
        path.write_text(session.model_dump_json(indent=2), encoding="utf-8")

    def load(self, session_id: str) -> Session | None:
        path = self._file_path(session_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return Session.model_validate(data)
        except Exception:
            return None

    def list_recent(self, limit: int = 20) -> list[Session]:
        sessions = []
        try:
            for file_path in sorted(self.store_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
                try:
                    data = json.loads(file_path.read_text(encoding="utf-8"))
                    sessions.append(Session.model_validate(data))
                except Exception:
                    continue
                if len(sessions) >= limit:
                    break
        except Exception:
            pass
        return sessions

    def delete(self, session_id: str) -> bool:
        path = self._file_path(session_id)
        if path.exists():
            path.unlink()
            return True
        return False
