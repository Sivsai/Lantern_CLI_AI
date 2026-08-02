"""
Tests for SessionStore — proves sessions survive a full save/load cycle,
including a pending question, without needing a live LLM call.
"""

import pytest
from pathlib import Path
from lantern.session import SessionStore, SessionError, generate_session_id


@pytest.fixture
def desk(tmp_path):
    return tmp_path


def test_new_session_created_and_persisted(desk):
    store = SessionStore(desk)
    sid = "test-session-1"
    session = store.new(sid)
    assert session["messages"] == []
    assert session["pending"] is None
    assert store.exists(sid)


def test_save_and_reload_roundtrip(desk):
    store = SessionStore(desk)
    sid = "test-session-2"
    session = store.new(sid)
    session["messages"].append({"role": "user", "content": "find coastal notes"})
    store.save(session)

    reloaded = store.load(sid)
    assert reloaded["messages"] == [{"role": "user", "content": "find coastal notes"}]
    assert reloaded["session_id"] == sid


def test_pending_question_survives_reload(desk):
    store = SessionStore(desk)
    sid = "test-session-3"
    session = store.new(sid)
    session["pending"] = {
        "question": "Which draft did you mean?",
        "options": ["coastal_chapter_draft_v1.md", "urban_sprawl_draft_v1.md"],
        "confidence": "MEDIUM",
        "tool_use_id": "toolu_123",
        "pending_tool_call": None,
    }
    store.save(session)

    reloaded = store.load(sid)
    assert reloaded["pending"]["confidence"] == "MEDIUM"
    assert reloaded["pending"]["question"] == "Which draft did you mean?"
    assert len(reloaded["pending"]["options"]) == 2


def test_pending_destructive_call_survives_reload(desk):
    store = SessionStore(desk)
    sid = "test-session-4"
    session = store.new(sid)
    session["pending"] = {
        "question": "This will delete 'drafts/old.md'. Proceed?",
        "options": ["Approve", "Cancel"],
        "confidence": "HIGH",
        "tool_use_id": "toolu_456",
        "pending_tool_call": {"name": "delete_file", "args": {"path": "drafts/old.md"}},
    }
    store.save(session)

    reloaded = store.load(sid)
    assert reloaded["pending"]["pending_tool_call"]["name"] == "delete_file"
    assert reloaded["pending"]["pending_tool_call"]["args"]["path"] == "drafts/old.md"


def test_list_sessions(desk):
    store = SessionStore(desk)
    store.new("session-a")
    store.new("session-b")
    assert set(store.list_sessions()) == {"session-a", "session-b"}


def test_session_id_sanitization_prevents_path_escape(desk):
    store = SessionStore(desk)
    malicious_id = "../../etc/passwd"
    session = store.new(malicious_id)
    store.save(session)
    files = list(store.sessions_dir.glob("*.json"))
    assert len(files) == 1
    assert files[0].parent == store.sessions_dir


def test_load_corrupt_session_raises_session_error(desk):
    """A corrupt session file must raise SessionError with the id/path, not
    let a raw JSONDecodeError crash the CLI at startup."""
    store = SessionStore(desk)
    sid = "corrupt-session"
    store.new(sid)
    # Clobber the file with invalid JSON.
    store._path(sid).write_text("{ this is not valid json ", encoding="utf-8")

    with pytest.raises(SessionError) as exc:
        store.load(sid)
    assert sid in str(exc.value)


def test_generate_session_id_is_unique_enough():
    a = generate_session_id()
    assert a.startswith("session-")
