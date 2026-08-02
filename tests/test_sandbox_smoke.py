"""
Early smoke tests for the path guard and file tools — proves the
foundation (steps 1-3) works before wiring the full LLM loop.
The full automated safety/session suite comes in a later step.
"""

import pytest
from pathlib import Path
from lantern.sandbox import safe_path, SandboxViolation
from lantern import tools


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("hello coastal chapter world")
    return tmp_path


def test_safe_path_allows_inside(desk):
    p = safe_path(desk, "notes/a.txt")
    assert p == (desk / "notes" / "a.txt").resolve()


def test_safe_path_blocks_parent_escape(desk):
    with pytest.raises(SandboxViolation):
        safe_path(desk, "../../etc/passwd")


def test_safe_path_blocks_absolute_escape(desk):
    with pytest.raises(SandboxViolation):
        safe_path(desk, "/etc/passwd")


def test_list_files(desk):
    out = tools.list_files(desk, ".")
    assert any("a.txt" in item for item in out)


def test_read_file(desk):
    content = tools.read_file(desk, "notes/a.txt")
    assert "coastal chapter" in content


def test_write_then_read_roundtrip(desk):
    tools.write_file(desk, "out/note.md", "# hi", overwrite=False)
    assert tools.read_file(desk, "out/note.md") == "# hi"


def test_write_blocks_overwrite_by_default(desk):
    tools.write_file(desk, "out/note.md", "one")
    with pytest.raises(tools.ToolError):
        tools.write_file(desk, "out/note.md", "two", overwrite=False)


def test_search_finds_keyword(desk):
    results = tools.search_files(desk, "coastal")
    assert len(results) == 1
    assert results[0]["file"] == "notes/a.txt"


def test_delete_outside_desk_blocked(desk):
    with pytest.raises(SandboxViolation):
        tools.delete_file(desk, "../outside.txt")
