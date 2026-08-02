# Transcript 05 -- Session Stopped and Resumed

**Category:** Session that is stopped and resumed
**Starting workspace:** Default `workspace_example/` with no modifications.

---

## Part 1: Start a task, exit mid-approval

```
$ python -m lantern.cli --desk workspace_example --session coastal-edit
Lantern is ready. Desk: /home/user/lantern/workspace_example
Session: coastal-edit  (resume later with --session coastal-edit)
Type a request, or 'exit' to quit.

editor> Move the coastal draft to a new folder called archive.
```

**Lantern's internal actions:**

1. **Tool call: `move_file`**
   `{"src": "drafts/coastal_chapter_draft_v1.md", "dst": "archive/coastal_chapter_draft_v1.md"}`

**Hard-coded gate fires:** `move_file` is unconditionally destructive.

```
[confidence: HIGH] This will move 'drafts/coastal_chapter_draft_v1.md' to 'archive/coastal_chapter_draft_v1.md'. Proceed?
  1. Approve
  2. Cancel

your answer> exit
Leaving this question pending. Resume with the same --session id to answer it.
```

Session state saved to `.lantern/sessions/coastal-edit.json` with
the pending approval question intact.

**Workspace effect so far:** No changes -- the move was not approved.

---

## Part 2: Resume and answer

```
$ python -m lantern.cli --desk workspace_example --session coastal-edit
Lantern is ready. Desk: /home/user/lantern/workspace_example
Session: coastal-edit  (resume later with --session coastal-edit)
Type a request, or 'exit' to quit.

Resuming a question from a previous session:

[confidence: HIGH] This will move 'drafts/coastal_chapter_draft_v1.md' to 'archive/coastal_chapter_draft_v1.md'. Proceed?
  1. Approve
  2. Cancel

your answer> 1
```

Move executed. Agent continues from where it stopped.

```
Lantern> Done. I've moved coastal_chapter_draft_v1.md to the archive
folder. The drafts folder now contains only the urban sprawl draft.

editor> exit
Session saved. Resume anytime with --session coastal-edit
```

**Final workspace effect:**
- `drafts/coastal_chapter_draft_v1.md` moved to
  `archive/coastal_chapter_draft_v1.md`
- `archive/` directory created automatically.
