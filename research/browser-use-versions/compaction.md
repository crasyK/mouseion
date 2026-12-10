# browser-use 1.0.12: compaction

Client-side, summary plus checkpoint (`agent/loop.py` `Compaction`, a port of Browser Use Pi's `src/context.ts`),
for models without server-side compaction: every Chat Completions model, so this entry's.

## When

Checked before every agent request (`Compaction._due`, a `before_model_request` capability):

- characters: `_chars(projected history)` + the instructions' characters (system prompt and workspace message),
  where `_chars` is bu-pi's `contextChars` (each message's plain form as `JSON.stringify` writes it, Pydantic AI's
  timestamps as fixed-width numbers) → due past **75% of `max_chars`**; `max_chars` = `Agent(max_context_chars=…)`,
  else 4 × the model's context window, else **240,000** (the window is unknown for `ChatOpenAI(model, base_url=…)`:
  Pydantic AI's profile has `context_window` None). So **past 180,000 characters** here;
- or tokens past 65% of the window (an estimate from the last response's usage plus the new messages' characters /
  4); never here (no window);
- `compact_at_tokens` (a build_agent option, not an `Agent` argument) replaces both.
- A provider's context-window error forces one compaction and the same request again; a second in that step ends the
  run.

The rebuild's `side.Trigger.due` mirrors it and the static check compares its counts with `_due`'s, request by
request (`checks/bu_side.py` logs them).

## What

`starts` = the indices of the responses not yet covered; nothing happens with fewer than three. `cut = starts[-2]`:
everything before the last two assistant/tool groups.

1. **Summary request** (`side-calls.md`): the plain form of `[previous checkpoint] + messages[covered:cut]`, redacted
   with the run's secrets, as `json.dumps(…, ensure_ascii=False)` inside `<conversation>`, then `SUMMARY_PROMPT`;
   system `SUMMARY_SYSTEM`; 12,000 output tokens; effort low; no tools; 120 s. An empty summary raises.
2. **Archive**: `<workspace>/.browser-use/context/<uuid4>.json`, `{"version": 1, "summary", "covered_messages": cut,
   "messages": plain}` (redacted). The uuid is random: the rebuild reads the path back from the next recorded
   request (NOTES.md gap 5).
3. **Checkpoint**: one user message, `CHECKPOINT.format(path=json.dumps(path), summary=json.dumps(summary),
   users=json.dumps(users))`, where `users` are the text of every user prompt before the cut (the task, earlier
   checkpoints, `DELIVER_NOW`). `json.dumps` with its defaults: ASCII escapes.
4. If the checkpoint plus the kept messages isn't smaller than the projection: `ValueError('it did not reduce the
   context; the original evidence was retained')`, logged; the request goes out with the full history and the next
   request tries again.
5. Else `s.checkpoint, s.covered = checkpoint, cut`: **only requests are projected** (`[checkpoint] +
   messages[cut:]`); the transcript stays whole (the separate judge reads it whole).

A later compaction summarises `[checkpoint] + messages[covered:cut]` and chains archives through the checkpoint
text.

## Not expected in the recording run

25 steps of short MiniWoB pages stay far below 180,000 characters. The static check covers it (scenario
`compaction`, `max_context_chars` small: two compactions, 6 requests byte-identical). Recording one needs a
long-running task or `max_context_chars` set (NOTES.md, For the user).
