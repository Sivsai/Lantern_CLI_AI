# Setup and Running Instructions

## Requirements

- Python 3.10+
- An Anthropic API key (set as `ANTHROPIC_API_KEY` environment variable)

## Installation

```bash
# Clone or unzip the project

# Create a virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# .venv\Scripts\activate   # Windows

# Install dependencies
pip install -r requirements.txt
```

The first run will download the `all-MiniLM-L6-v2` sentence-transformer
model (~80 MB) for semantic search. Subsequent runs use the cached model.

## Running Lantern

```bash
# Set your API key
export ANTHROPIC_API_KEY=""


# Start a new session in the example workspace
python -m lantern.cli --desk workspace_example

# Resume an existing session
python -m lantern.cli --desk workspace_example --session <session-id>

# List saved sessions
python -m lantern.cli --desk workspace_example --list-sessions
```

Inside the prompt, type natural-language requests. Type `exit` or
`quit` to save the session and leave. Press Ctrl+C to save and exit
immediately.

## Running Tests

```bash
# From the project root
pytest tests/ -v
```

Tests do not require an API key -- they test sandbox, confidence,
session, and policy logic using mocks and fixtures only. The one
exception is `test_policy.py::test_evaluate_action_with_no_policies_defaults_allowed`
which tests offline logic and also needs no API key.

## Recorded test runs

Pre-recorded transcripts are in the `transcripts/` folder. Each file
documents one complete interaction: the starting workspace state, exact
user messages, Lantern's responses (including confidence levels and tool
calls), and the final effect on the workspace. See the README in that
folder for an index of what each transcript demonstrates.
