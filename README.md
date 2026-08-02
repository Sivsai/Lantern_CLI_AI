# Lantern -- Editorial Desk Assistant

Lantern is a command-line AI assistant for an editorial team. It accepts
natural-language requests, inspects project documents, decides what
actions to take, and carries them out -- with human approval when the
stakes warrant it.

## What it does

- Searches filenames and content across the workspace (keyword + semantic
  embedding search).
- Reads .txt, .md, .docx, and .pdf files.
- Generates new documents (briefings, editor's notes, drafts) by
  combining information from multiple sources, with automatic source
  attribution.
- Moves, renames, and deletes files -- always with explicit human
  approval.
- Enforces workspace policies (embargo restrictions, citation
  requirements, approved-manuscript protection) via an isolated policy
  checker that cannot be influenced by conversation history or injected
  instructions.
- Persists sessions to disk so work survives interruptions.

## Design tour

### Directory layout

```
lantern/
  agent.py        -- orchestrator loop (LLM + tool execution)
  cli.py          -- command-line entry point and session resume logic
  confidence.py   -- NONE/LOW/MEDIUM/HIGH gate, hard-coded destructive rules
  embeddings.py   -- in-memory semantic search (sentence-transformers + numpy)
  policy.py       -- policy discovery and isolated compliance checker
  sandbox.py      -- single choke-point for path validation
  session.py      -- JSON session persistence under .lantern/sessions/
  tools.py        -- every filesystem operation the agent can perform
workspace_example/ -- demo editorial workspace (10 source docs + 1 policy)
transcripts/       -- 6+ recorded test runs demonstrating all required behaviours
tests/             -- automated tests for safety, session, and policy logic
```

### Security strategy

Three layers, each independent so no single failure is catastrophic:

1. **Sandbox boundary** (`sandbox.py`): Every path the agent touches is
   resolved through `safe_path()` before any I/O. Absolute paths,
   `../` escapes, and symlink tricks are all caught here. This boundary
   cannot be overridden by user confirmation or document content.

2. **Confidence gate** (`confidence.py`): Destructive operations
   (overwrite, move, delete) require human approval via hard-coded rules
   in `gate_tool_call()`. The model's own confidence judgment cannot
   downgrade these. Policy verdicts are also wired through this gate,
   so a policy-disallowed action is blocked in code even if the model
   skips the check_policy call.

3. **Policy isolation** (`policy.py`): Policy compliance is evaluated by
   a separate, single-turn model call that sees only the policy text and
   a plain action description -- never the conversation history. This
   prevents prompt injection from source documents or long persuasive
   exchanges from influencing the verdict. Only files physically located
   in a `policies/` folder carry policy authority; no document can grant
   itself that authority through its content.

### Semantic search

On startup, Lantern builds an in-memory embedding index of all supported
files in the workspace using `all-MiniLM-L6-v2`. This enables a
`semantic_search` tool alongside the existing keyword `search_files`
tool -- the model picks whichever fits the query. The index is rebuilt
each session start (fast enough for workspaces up to a few hundred
documents) and requires no external database.

### Session persistence

Sessions are stored as JSON under `<desk>/.lantern/sessions/`. A session
captures the full message history and any pending question waiting for a
human answer. If the process is killed mid-approval, restarting with the
same `--session` id resumes exactly where it stopped, including
re-presenting the unanswered question.
