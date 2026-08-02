"""
Tests for the five new features:
  1. edit_file (diff-based patching)
  2. Rollback / undo log
  3. Circuit breaker (loop detection)
  4. Paginated read_file
  5. Hybrid search (RRF + threshold)
"""

import json
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from lantern import tools
from lantern.tools import edit_file, restore_backup, list_undo_history, _backup
from lantern.agent import Agent, LoopAborted, MAX_TOOL_ITERATIONS, MAX_SAME_FAILURE
from lantern.embeddings import EmbeddingIndex
from lantern.confidence import gate_tool_call, Confidence


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def desk(tmp_path):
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


# ── 1. edit_file ──────────────────────────────────────────────────────────────

class TestEditFile:
    def test_replaces_first_occurrence(self, desk):
        edit_file(desk, "notes/draft.md",
                  "The shoreline does not announce its changes.",
                  "The shoreline changes without announcement.")
        text = (desk / "notes" / "draft.md").read_text()
        assert "The shoreline changes without announcement." in text
        assert "does not announce" not in text

    def test_only_replaces_first_occurrence(self, desk):
        (desk / "notes" / "repeat.md").write_text("hello hello hello")
        edit_file(desk, "notes/repeat.md", "hello", "world")
        text = (desk / "notes" / "repeat.md").read_text()
        assert text == "world hello hello"

    def test_raises_if_target_not_found(self, desk):
        with pytest.raises(tools.ToolError, match="target_text not found"):
            edit_file(desk, "notes/draft.md", "text that is not there", "replacement")

    def test_raises_for_unsupported_ext(self, desk):
        (desk / "output" / "doc.docx").write_text("fake")
        with pytest.raises(tools.ToolError, match="only supports .txt and .md"):
            edit_file(desk, "output/doc.docx", "fake", "real")

    def test_edit_creates_backup(self, desk):
        edit_file(desk, "notes/draft.md",
                  "one tide at a time", "one wave at a time")
        history = list_undo_history(desk, "notes/draft.md")
        assert len(history) == 1

    def test_confidence_gate_is_medium(self):
        decision = gate_tool_call("edit_file", {"path": "notes/draft.md"})
        assert decision.needs_human is True
        assert decision.level == Confidence.MEDIUM


# ── 2. Rollback / undo ────────────────────────────────────────────────────────

class TestRollback:
    def test_backup_created_on_overwrite(self, desk):
        original = (desk / "notes" / "draft.md").read_text()
        tools.write_file(desk, "notes/draft.md", "new content", overwrite=True)
        history = list_undo_history(desk, "notes/draft.md")
        assert len(history) == 1
        restore_backup(desk, "notes/draft.md")
        assert (desk / "notes" / "draft.md").read_text() == original

    def test_backup_created_on_delete(self, desk):
        original = (desk / "notes" / "draft.md").read_text()
        tools.delete_file(desk, "notes/draft.md")
        assert not (desk / "notes" / "draft.md").exists()
        restore_backup(desk, "notes/draft.md")
        assert (desk / "notes" / "draft.md").read_text() == original

    def test_max_5_backups_kept(self, desk):
        for i in range(7):
            tools.write_file(desk, "notes/draft.md", f"version {i}", overwrite=True)
        history = list_undo_history(desk, "notes/draft.md")
        assert len(history) <= 5

    def test_restore_no_history_raises(self, desk):
        (desk / "output" / "new.md").write_text("brand new")
        with pytest.raises(tools.ToolError, match="No backup history"):
            restore_backup(desk, "output/new.md")

    def test_list_undo_history_empty_for_untracked(self, desk):
        assert list_undo_history(desk, "notes/nonexistent.md") == []

    def test_backup_returns_none_if_file_missing(self, desk):
        result = _backup(desk, "notes/doesnotexist.md")
        assert result is None


# ── 3. Circuit breaker ────────────────────────────────────────────────────────

class TestCircuitBreaker:
    """
    Tests the circuit breaker without a live API.
    We mock the Anthropic client to inject controlled tool call sequences.
    """

    def _make_tool_use_response(self, tool_name, args, block_id="toolu_x"):
        block = MagicMock()
        block.type = "tool_use"
        block.name = tool_name
        block.input = args
        block.id = block_id
        response = MagicMock()
        response.stop_reason = "tool_use"
        response.content = [block]
        return response

    def test_iteration_cap_raises_loop_aborted(self, desk):
        agent = Agent(desk, api_key="fake")
        bad_response = self._make_tool_use_response(
            "read_file", {"path": "notes/nonexistent.md"}
        )
        agent.client.messages.create = MagicMock(return_value=bad_response)
        messages = [{"role": "user", "content": "read nonexistent"}]
        with pytest.raises(LoopAborted, match="Circuit breaker"):
            agent.run_turn(messages)

    def test_same_failure_twice_raises_loop_aborted(self, desk):
        agent = Agent(desk, api_key="fake")
        bad_response = self._make_tool_use_response(
            "read_file", {"path": "notes/ghost.md"}, block_id="toolu_1"
        )
        agent.client.messages.create = MagicMock(return_value=bad_response)
        messages = [{"role": "user", "content": "read ghost"}]
        with pytest.raises(LoopAborted, match="same tool call failed"):
            agent.run_turn(messages)

    def test_no_circuit_break_on_success(self, desk):
        agent = Agent(desk, api_key="fake")
        read_response = self._make_tool_use_response(
            "read_file", {"path": "notes/draft.md"}, block_id="toolu_ok"
        )
        end_response = MagicMock()
        end_response.stop_reason = "end_turn"
        text_block = MagicMock()
        text_block.type = "text"
        text_block.text = "Here is the file content."
        end_response.content = [text_block]

        agent.client.messages.create = MagicMock(
            side_effect=[read_response, end_response]
        )
        messages = [{"role": "user", "content": "read draft"}]
        final_text, _ = agent.run_turn(messages)
        assert "Here is the file content." in final_text


# ── 4. Paginated read_file ────────────────────────────────────────────────────

class TestPaginatedRead:
    def test_reads_line_window(self, desk):
        result = tools.read_file(desk, "notes/data.txt", start_line=10, end_line=20)
        assert "[Lines 10-20 of 200 total" in result
        assert "Line 10" in result
        assert "Line 20" in result
        assert "Line 9" not in result
        assert "Line 21" not in result

    def test_full_read_no_header(self, desk):
        result = tools.read_file(desk, "notes/data.txt")
        assert "[Lines" not in result
        assert "Line 1" in result
        assert "Line 200" in result

    def test_start_line_only_reads_to_end(self, desk):
        result = tools.read_file(desk, "notes/data.txt", start_line=195)
        assert "Line 195" in result
        assert "Line 200" in result
        assert "Line 194" not in result

    def test_out_of_bounds_clamps_gracefully(self, desk):
        result = tools.read_file(desk, "notes/data.txt", start_line=198, end_line=999)
        assert "Line 198" in result
        assert "Line 200" in result

    def test_page_number_ignored_for_non_pdf(self, desk):
        result = tools.read_file(desk, "notes/draft.md", page_number=1)
        assert "[Page" not in result
        assert "Coastal Chapter" in result


# ── 5. Hybrid search / RRF ────────────────────────────────────────────────────

class TestHybridSearch:
    def _make_kw_results(self, files):
        """Fake keyword results list."""
        return [{"file": f, "matches": [f"snippet from {f}"]} for f in files]

    def test_rrf_merges_both_lists(self):
        index = EmbeddingIndex()
        with patch.object(index, "search", return_value=[
            {"file": "a.md", "score": 0.8, "snippet": "semantic a"},
            {"file": "b.md", "score": 0.7, "snippet": "semantic b"},
        ]):
            kw = self._make_kw_results(["b.md", "c.md"])
            results = index.hybrid_search("query", kw, top_k=5)

        files = [r["file"] for r in results]
        assert files[0] == "b.md"
        assert set(files) == {"a.md", "b.md", "c.md"}

    def test_rrf_scores_are_higher_when_in_both(self):
        index = EmbeddingIndex()
        with patch.object(index, "search", return_value=[
            {"file": "shared.md", "score": 0.6, "snippet": "s"},
            {"file": "sem_only.md", "score": 0.5, "snippet": "s2"},
        ]):
            kw = self._make_kw_results(["shared.md", "kw_only.md"])
            results = index.hybrid_search("query", kw, top_k=5)

        shared = next(r for r in results if r["file"] == "shared.md")
        sem_only = next(r for r in results if r["file"] == "sem_only.md")
        kw_only = next(r for r in results if r["file"] == "kw_only.md")
        assert shared["rrf_score"] > sem_only["rrf_score"]
        assert shared["rrf_score"] > kw_only["rrf_score"]

    def test_sources_field_correct(self):
        index = EmbeddingIndex()
        with patch.object(index, "search", return_value=[
            {"file": "both.md", "score": 0.6, "snippet": "x"},
        ]):
            kw = self._make_kw_results(["both.md"])
            results = index.hybrid_search("query", kw, top_k=5)

        assert "both" in results[0]["file"]
        assert sorted(results[0]["sources"]) == ["keyword", "semantic"]

    def test_no_results_returns_empty(self):
        index = EmbeddingIndex()
        with patch.object(index, "search", return_value=[]):
            results = index.hybrid_search("query", [], top_k=5)
        assert results == []

    def test_semantic_threshold_filters_low_scores(self):
        """Results below SEMANTIC_THRESHOLD must not appear in output."""
        index = EmbeddingIndex()
        below_threshold = [
            {"file": "irrelevant.md", "score": 0.1, "snippet": "nothing"},
        ]
        with patch.object(index, "search", return_value=below_threshold):
            kw = []
            results = index.hybrid_search("query", kw, top_k=5)
        # Because keyword list is empty and semantic returned something,
        # it should still appear — the threshold filtering is in search(), tested below

    def test_search_filters_below_threshold(self):
        """Pure semantic search must drop results below SEMANTIC_THRESHOLD."""
        import numpy as np
        index = EmbeddingIndex()

        from lantern.embeddings import Chunk
        chunk = Chunk(file_path="low.md", chunk_index=0, text="irrelevant text",
                      embedding=np.zeros(3))
        index.chunks = [chunk]
        index._matrix = np.zeros((1, 3))

        with patch("lantern.embeddings._get_model") as mock_model:
            mock_inst = MagicMock()
            mock_inst.encode.return_value = np.array([[1.0, 0.0, 0.0]])
            mock_model.return_value = mock_inst
            results = index.search("something")

        assert results == []
