"""Fixtures shared across the test suite."""

import pytest


@pytest.fixture
def desk(tmp_path):
    """A minimal editorial desk with a draft, a long file, and an output dir."""
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "draft.md").write_text(
        "# Coastal Chapter\n\nThe shoreline does not announce its changes.\n"
        "It simply arrives, one tide at a time.\n"
    )
    (tmp_path / "notes" / "data.txt").write_text(
        "\n".join(f"Line {i}" for i in range(1, 201))
    )
    (tmp_path / "output").mkdir()
    return tmp_path
