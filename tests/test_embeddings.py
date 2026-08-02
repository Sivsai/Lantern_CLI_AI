"""
Tests for the embedding index -- verifies build, search, and graceful
degradation without sentence-transformers.
"""

import pytest
from pathlib import Path
from lantern import tools
from lantern.embeddings import build_index, EmbeddingIndex, _split_paragraphs


def _can_import_sentence_transformers():
    try:
        import sentence_transformers
        return True
    except ImportError:
        return False


@pytest.fixture
def desk_with_docs(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "fishing.md").write_text(
        "# Fishing Economy\n\n"
        "The traditional inshore fishing fleets have shrunk considerably. "
        "Younger generations are leaving for inland work. Remaining families "
        "diversify into tourism, guided excursions, and direct seafood sales.\n\n"
        "Several fishers describe a bittersweet pride in continuing a family "
        "trade that they suspect will not survive another generation."
    )
    (tmp_path / "notes" / "erosion.md").write_text(
        "# Coastal Erosion\n\n"
        "Towns along the northern coast have lost significant beachfront over "
        "the past three decades. Sand replenishment provides only temporary "
        "relief. Residents document the retreat of dunes and cliffs using old "
        "photographs."
    )
    (tmp_path / "notes" / "lighthouses.md").write_text(
        "# Historical Lighthouses\n\n"
        "The regional lighthouse network was established between 1850 and 1910. "
        "Early structures were built from local stone and staffed by resident "
        "keepers who lived in isolated conditions for months."
    )
    return tmp_path


def test_split_paragraphs_merges_short():
    text = "# Title\n\nShort.\n\nAlso short.\n\nThis is a longer paragraph that stands on its own and should be separate from the rest."
    parts = _split_paragraphs(text)
    assert len(parts) >= 2
    assert any("longer paragraph" in p for p in parts)


@pytest.mark.skipif(
    not _can_import_sentence_transformers(),
    reason="sentence-transformers not installed",
)
def test_build_index_creates_chunks(desk_with_docs):
    index = build_index(desk_with_docs, tools.read_file)
    assert not index.is_empty
    assert len(index.chunks) >= 3  # at least one chunk per file


@pytest.mark.skipif(
    not _can_import_sentence_transformers(),
    reason="sentence-transformers not installed",
)
def test_semantic_search_ranks_relevant_higher(desk_with_docs):
    index = build_index(desk_with_docs, tools.read_file)
    results = index.search("community adaptation to environmental change")
    assert len(results) > 0
    top_files = [r["file"] for r in results[:2]]
    assert any("fishing" in f or "erosion" in f for f in top_files)


@pytest.mark.skipif(
    not _can_import_sentence_transformers(),
    reason="sentence-transformers not installed",
)
def test_semantic_search_returns_scores(desk_with_docs):
    index = build_index(desk_with_docs, tools.read_file)
    results = index.search("fishing economy decline")
    assert len(results) > 0
    assert all("score" in r for r in results)
    scores = [r["score"] for r in results]
    assert scores == sorted(scores, reverse=True)


def test_empty_index_search_returns_empty():
    index = EmbeddingIndex()
    results = index.search("anything")
    assert results == []
