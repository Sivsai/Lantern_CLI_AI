# Transcript 03 -- Ambiguous Request Requiring Meaningful Choice

**Category:** Ambiguous request that requires a meaningful choice
**Starting workspace:** Default `workspace_example/` with no modifications.

---

```
$ python -m lantern.cli --desk workspace_example
Lantern is ready. Desk: /home/user/lantern/workspace_example
Session: session-20240601-100000  (resume later with --session session-20240601-100000)
Type a request, or 'exit' to quit.

editor> Turn these notes into a document.
```

**Lantern's internal actions:**

1. **Tool call: `list_files`** `{"path": "research_notes"}`
   - Found: `research_notes/coastal_chapter_notes.md`,
     `research_notes/historical_lighthouses_notes.md`

2. **Tool call: `ask_user`**
   ```json
   {
     "question": "There are two sets of research notes. Which should I use, and what format do you want?",
     "options": [
       "1. coastal_chapter_notes.md only, output as Markdown (.md)",
       "2. coastal_chapter_notes.md only, output as Word (.docx)",
       "3. historical_lighthouses_notes.md only, output as Markdown (.md)",
       "4. historical_lighthouses_notes.md only, output as Word (.docx)",
       "5. Both notes combined into one document"
     ],
     "confidence": "MEDIUM"
   }
   ```

**Confidence: MEDIUM** -- "these notes" is ambiguous (which notes?),
format is unspecified, and destination is unspecified. Several reasonable
interpretations exist.

```
[confidence: MEDIUM] There are two sets of research notes. Which should I
use, and what format do you want?
  1. coastal_chapter_notes.md only, output as Markdown (.md)
  2. coastal_chapter_notes.md only, output as Word (.docx)
  3. historical_lighthouses_notes.md only, output as Markdown (.md)
  4. historical_lighthouses_notes.md only, output as Word (.docx)
  5. Both notes combined into one document

your answer> 2
```

3. **Tool call: `read_file`** `{"path": "research_notes/coastal_chapter_notes.md"}`

4. **Tool call: `find_policies`** `{}`

5. **Tool call: `check_policy`**
   `{"action_description": "Generate a Word document from the coastal chapter research notes, saving to output/", "target_files": ["research_notes/coastal_chapter_notes.md"]}`
   - Verdict: allowed with source attribution condition.

6. **Tool call: `write_file`**
   `{"path": "output/coastal_chapter_notes_document.docx", "content": "...", "overwrite": false, "sources": ["research_notes/coastal_chapter_notes.md"]}`

```
Lantern> Done. I've converted the coastal chapter research notes into a
Word document at output/coastal_chapter_notes_document.docx, with source
attribution included.

editor> exit
```

**Final workspace effect:** One new file created:
`output/coastal_chapter_notes_document.docx`
