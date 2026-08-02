"""
llm.py — small shared helpers for talking to the Anthropic API.

Keeps the model name and response-unpacking in one place so the agent
loop and the isolated policy checker can't drift apart.
"""

DEFAULT_MODEL = "claude-sonnet-4-6"


def response_text(response) -> str:
    """Concatenate the text blocks of an Anthropic message response."""
    return "".join(block.text for block in response.content if block.type == "text")
