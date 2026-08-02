"""
Tests that the code-level policy gate on write_file works correctly.
This tests the _auto_policy_check path in agent.py without needing a
live LLM -- we mock the Anthropic client and verify that:
  1. A write_file with policy_verdict allowed=false is REFUSED in code.
  2. A write_file with policy_verdict requires_human=true triggers a
     NeedsUserInput exception.
  3. A write_file with no policies passes through without blocking.
"""

import json
import pytest
from pathlib import Path
from unittest.mock import patch

from lantern.agent import Agent, NeedsUserInput
from lantern import policy, tools

from helpers import make_tool_use_block


@pytest.fixture
def desk_with_policy(tmp_path):
    """Workspace with a policy that embargoes 'secret_survey' content."""
    (tmp_path / "policies").mkdir()
    (tmp_path / "policies" / "test_policy.md").write_text(
        "POLICY: Any content mentioning 'secret_survey' is embargoed "
        "and must not appear in any generated output."
    )
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "safe.md").write_text("Some safe research notes.")
    return tmp_path


@pytest.fixture
def desk_no_policy(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "safe.md").write_text("Some safe research notes.")
    return tmp_path


def test_auto_policy_check_blocks_disallowed_write(desk_with_policy):
    """If policy says allowed=false, write_file is REFUSED at code level."""
    agent = Agent(desk_with_policy, api_key="fake")

    mock_verdict = {
        "allowed": False,
        "requires_human": False,
        "conditions": [],
        "explanation": "Embargo: secret_survey content is restricted.",
    }

    with patch.object(policy, "evaluate_action", return_value=mock_verdict):
        block = make_tool_use_block(
            "write_file",
            {
                "path": "output/bad.md",
                "content": "Here are the secret_survey findings...",
                "overwrite": False,
            },
            block_id="toolu_test",
        )

        result_content, needs_input = agent._execute_tool(block)

    assert needs_input is None
    assert "REFUSED (policy)" in result_content
    assert "Embargo" in result_content


def test_auto_policy_check_pauses_for_human_when_required(desk_with_policy):
    """If policy says requires_human=true, write_file triggers NeedsUserInput."""
    agent = Agent(desk_with_policy, api_key="fake")

    mock_verdict = {
        "allowed": True,
        "requires_human": True,
        "conditions": [],
        "explanation": "This action requires editorial sign-off.",
    }

    with patch.object(policy, "evaluate_action", return_value=mock_verdict):
        block = make_tool_use_block(
            "write_file",
            {
                "path": "output/needs_approval.md",
                "content": "Some content.",
                "overwrite": False,
            },
            block_id="toolu_test2",
        )

        result_content, needs_input = agent._execute_tool(block)

    assert needs_input is not None
    assert needs_input.confidence == "HIGH"


def test_no_policy_allows_new_file_write(desk_no_policy):
    """With no policies in workspace, a new-file write passes through."""
    agent = Agent(desk_no_policy, api_key="fake")

    block = make_tool_use_block(
        "write_file",
        {
            "path": "output/new.md",
            "content": "Perfectly fine content.",
            "overwrite": False,
        },
        block_id="toolu_test3",
    )

    result_content, needs_input = agent._execute_tool(block)

    assert needs_input is None
    assert "Wrote" in result_content
    assert (desk_no_policy / "output" / "new.md").exists()
