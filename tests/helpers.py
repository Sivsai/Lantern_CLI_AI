"""Builders for fake Anthropic responses, shared by the agent-level tests."""

from unittest.mock import MagicMock


def make_tool_use_block(tool_name: str, args: dict, block_id: str = "toolu_x"):
    """A stand-in for one Anthropic `tool_use` content block."""
    block = MagicMock()
    block.type = "tool_use"
    block.name = tool_name
    block.input = args
    block.id = block_id
    return block


def make_tool_use_response(tool_name: str, args: dict, block_id: str = "toolu_x"):
    """A model response that asks for a single tool call."""
    response = MagicMock()
    response.stop_reason = "tool_use"
    response.content = [make_tool_use_block(tool_name, args, block_id)]
    return response


def make_text_response(text: str):
    """A model response that ends the turn with plain text."""
    text_block = MagicMock()
    text_block.type = "text"
    text_block.text = text
    response = MagicMock()
    response.stop_reason = "end_turn"
    response.content = [text_block]
    return response
