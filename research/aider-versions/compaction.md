# Aider 0.86.2: compaction (the chat-history summary)

Sources: `aider/history.py` (`ChatSummary`), `aider/coders/base_coder.py` (`summarize_start/worker/end`,
`move_back_cur_messages`, `format_chat_chunks`), `aider/main.py`, `aider/prompts.py`. Observed in the `summary`
scenario (`README.md`, Drivers).

## 1. What is summarised, and when

Only `done_messages` (finished turns) are ever summarised; the system message, examples, repo map, files and the
current turn are rebuilt every request and never shrink. In a `--message` run `done` grows only when an applied edit
is committed: `move_back_cur_messages` moves `cur` into `done`, **then** calls `summarize_start()`, **then** appends the
commit note (user) and "Ok." (assistant).

`summarize_start()` runs only if `summarizer.too_big(done)`: the sum of `litellm.token_counter(model, [msg])` over the
messages exceeds `max_chat_history_tokens`. That limit is `--max-chat-history-tokens` or the model's
`min(max(max_input_tokens / 16, 1024), 8192)`, **1,024 tokens** for an unknown model (no `max_input_tokens`). One
task text plus one whole-file reply passes it easily, so in practice a summary request follows most commits.

It starts a **non-daemon thread** (`summarize_worker`), which snapshots `list(done)` and calls
`ChatSummary.summarize(snapshot)`.

## 2. The summary request

`ChatSummary.summarize_real`: if the messages fit, nothing; with ≤4 messages (or depth > 3) everything goes into one
`summarize_all`; otherwise the tail that fits in half the budget is kept, the head (ending on an assistant message,
capped at `max_input_tokens − 512`, 4,096 − 512 here) is summarised, and the result recurses if summary + tail is still
too big. `summarize_all(messages)` sends:

```json
{"messages":[{"role":"system","content":"<prompts.summarize>"},{"role":"user","content":"# USER\n<text>\n# ASSISTANT\n<text>\n…"}],"model":"kit.glm-5.3-flash","temperature":0}
```

- system (`prompts.summarize`, verbatim): "\*Briefly\* summarize this partial conversation about programming.\nInclude
  less detail about older parts and more detail about the most recent messages.\nStart a new paragraph every time the
  topic changes!\n\nThis is only part of a longer conversation so \*DO NOT\* conclude the summary with language like
  \"Finally, ...\". Because the conversation continues after the summary.\nThe summary \*MUST\* include the function
  names, libraries, packages that are being discussed.\nThe summary \*MUST\* include the filenames that are being
  referenced by the assistant inside the \`\`\`...\`\`\` fenced code blocks!\nThe summaries \*MUST NOT\* include
  \`\`\`...\`\`\` fenced code blocks!\n\nPhrase the summary with the USER in first person, telling the ASSISTANT about
  the conversation.\nWrite \*as\* the user.\nThe user should refer to the assistant as \*you\*.\nStart the summary with
  \"I asked you...\".\n" (exact bytes in `aider/prompts.py`);
- user: for each USER/ASSISTANT message `"# " + ROLE + "\n" + content`, plus `"\n"` if the content does not end with
  one; no separator otherwise;
- not streamed, `temperature: 0`, effort in `extra_body` if forced; models tried: weak then main (the same model),
  through `simple_send_with_retries`.

The answer becomes `[{"role":"user","content":"I spoke to you previously about a number of things.\n" + summary}]`,
plus `{"role":"assistant","content":"Ok."}` (and the kept tail, if split).

## 3. Why the result is usually thrown away

`summarize_end()` runs at the start of the next `format_chat_chunks()` (the next request): it joins the thread and
replaces `done` with the summary **only if the snapshot still equals `done`**. But `move_back_cur_messages` appends the
commit note and "Ok." right after starting the thread. The worker copies `done` as its first statement; in the
offline runs it always copied **before** the append (its summary request ended with the assistant reply, not the
commit note), so the snapshot never matched and the summary was discarded: the next request carried the full
history. If the main thread wins the race, the snapshot includes the note, matches, and the next request carries the
summary instead. **Which of the two happens is timing, not data**: a rebuild has to read it from the recording.

The last commit of a run starts a summary that nothing will use; `main()` returns, and the interpreter waits for the
non-daemon thread, so that request is sent (and answered) before the process exits.

## 4. Context-window overflow

There is no other compaction. With an unknown context window `check_tokens` never warns, the reminder is always
added, and a request that the endpoint rejects as too long (`ContextWindowExceededError`) ends the turn (printed
"token limit" help, `exhausted`); `FinishReasonLength` likewise ends it (no prefill continuation for an unknown
model).
