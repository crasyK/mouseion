# AIDE ML 0.2.2: compaction

None. AIDE keeps no conversation, so there is nothing to compact: every request is rebuilt from the journal. Two
things bound or grow a request's size instead:

- the **execution output** is trimmed per node to 5,100 characters (the first and last 2,500; `tree-search.md`);
- the **memory** section (draft and improve) holds one entry per good node with its whole plan and summary, and is
  **not bounded**: in a long run it grows with every good step. Nothing checks the context window; an endpoint error
  for an over-long request is a 400 that kills the run (`side-calls.md`). With 8 steps it stays small (a few thousand
  characters).

The data preview has its own bound (the simple form above 6,000 characters), fixed for the run.
