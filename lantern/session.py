

import json
import re
from datetime import datetime, timezone
from pathlib import Path

SESSIONS_SUBDIR = ".lantern/sessions"


class SessionError(Exception):
    """Raised when a session file exists but cannot be loaded (corrupt/malformed).

    Surfaced instead of letting a raw JSONDecodeError escape, so the CLI can
    report which session is unreadable rather than crashing with a traceback.
    """
    pass


class SessionStore:
    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.sessions_dir = self.base_dir / SESSIONS_SUBDIR
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        safe_id = _sanitize_id(session_id)
        return self.sessions_dir / f"{safe_id}.json"

    def exists(self, session_id: str) -> bool:
        return self._path(session_id).exists()

    def new(self, session_id: str) -> dict:
        session = {"session_id": session_id, "messages": [], "pending": None}
        self.save(session)
        return session

    def load(self, session_id: str) -> dict:
        path = self._path(session_id)
        with open(path, "r", encoding="utf-8") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError as e:
                raise SessionError(
                    f"Session '{session_id}' is corrupt and could not be read "
                    f"({path}): {e}"
                ) from e

    def save(self, session: dict) -> None:
        path = self._path(session["session_id"])
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(session, f, indent=2, default=_json_fallback)
        tmp.replace(path)  # atomic-ish swap, avoids truncated files on crash

    def list_sessions(self) -> list[str]:
        return sorted(p.stem for p in self.sessions_dir.glob("*.json"))


def generate_session_id() -> str:
    return datetime.now(timezone.utc).strftime("session-%Y%m%d-%H%M%S")


def _sanitize_id(session_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]", "_", session_id)
    if not cleaned:
        raise ValueError("Invalid session id")
    return cleaned


def _json_fallback(obj):
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return str(obj)
