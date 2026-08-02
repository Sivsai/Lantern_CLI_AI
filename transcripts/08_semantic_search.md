# Transcript 08 -- Semantic Search Demonstration

**Category:** Demonstrates the semantic embedding search advantage over
keyword-only search
**Starting workspace:** Default `workspace_example/` with no modifications.

---

```
editor> What do we know about how communities are responding to
environmental change?
```

**Lantern's internal actions:**

1. **Tool call: `semantic_search`**
   `{"query": "community response environmental change adaptation"}`
   - Top results by cosine similarity:
     - `interviews/interview_marine_biologist.md` (score: 0.71) --
       section on community response describes shift from resistance
       to adaptive posture
     - `research_notes/coastal_chapter_notes.md` (score: 0.65) --
       section on erosion describes residents documenting changes
       themselves
     - `interviews/interview_local_fisherman.md` (score: 0.58) --
       Tomas describes diversification as "necessary evolution"
     - `meeting_records/editorial_meeting_2024_04.md` (score: 0.47) --
       adaptation framing agreed as narrative direction

   Note: a keyword search for "community response environmental change"
   would have missed the fisherman interview entirely (the word
   "environmental" never appears in it) and would have ranked the
   meeting record higher than the marine biologist interview based on
   snippet density. The embedding model captures semantic proximity
   between "environmental change" and "warmer water", "shifting
   coastlines", "changing fishing economies" etc.

2. **Tool call: `read_file`** -- reads top 3 files for full context.

**Confidence: NONE** -- read-only retrieval, no ambiguity.

```
Lantern> Across the workspace, there's a consistent picture of
communities moving from resistance toward adaptation:

Dr. Elena Marsh (marine biologist interview) describes a noticeable
shift over the past five years from fighting change -- sandbagging,
lobbying for seawalls -- toward adaptive strategies including managed
retreat conversations that would have been unthinkable a decade ago.
She credits younger residents and fishing families for driving this.

Tomas Alvarez (fisherman interview) embodies this shift personally:
his family has diversified from pure fishing into tourism charters and
direct restaurant sales. He frames it as "necessary evolution" rather
than loss, though he's candid that the trade may not survive another
generation in its current form.

The coastal chapter research notes describe a parallel dynamic on land:
residents have largely stopped expecting government intervention on
erosion and instead document coastline retreat themselves using old
photographs.

The April editorial meeting confirmed that the coastal chapter will use
"adaptation" as its narrative framing rather than a purely elegiac
approach, which aligns with these source perspectives.

editor> exit
```

**Final workspace effect:** No files created, modified, or deleted.
