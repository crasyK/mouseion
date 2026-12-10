# OpenHands SDK 1.64.1: compaction

## 1. Under Harbor: none

Harbor's `openhands_sdk_runner.py` builds `Agent(llm, tools, agent_context)` without a `condenser`, so
`prepare_llm_messages` returns the whole event view every step. When the endpoint rejects a request as too long
(`LLMContextWindowExceedError`), `Agent.step` finds no condenser that handles condensation requests, logs a warning and
**re-raises**: the conversation errors and the run ends. (Over the 500-iteration limit it stops too.) Long
Terminal-Bench trials therefore end at the model's context window rather than compacting.

The only per-message limit is the tools' own (`tool-results.md`: terminal 30,000 characters, 10,000 lines of
scrollback).

## 2. OpenHands's own default: `LLMSummarizingCondenser` (for reference)

`openhands.tools.preset.default.get_default_agent` (used by the OpenHands CLI and the agent server) sets
`default_condenser(llm)` = `LLMSummarizingCondenser(llm=<copy, usage_id "condenser">, max_size=80, keep_first=4)`
(`openhands-sdk/openhands/sdk/context/condenser/llm_summarizing_condenser.py`):

- **Trigger:** the view has more than `max_size` events, or (with `max_tokens` or a known input limit) the total
  token count exceeds it, or a `CondensationRequest` (after a context-window error) arrives.
- **What is kept:** the first `keep_first` events (the system prompt event and the task, then the first action
  pair with 4) and a tail of about `max_size // 2 − keep_first − 1` events; the middle is forgotten, and it must be
  at least `minimum_progress` (10%) of the view.
- **The request** (`side-calls.md` §3): system `summarizing_system.j2` (the USER_CONTEXT / TASK_TRACKING / COMPLETED /
  PENDING / CURRENT_STATE / CODE_STATE … format, verbatim in `example-request-1.64.1.json`), user
  `summarizing_events.j2`: each forgotten event (and an earlier summary first) as `<EVENT>\n{{ str(event) }}\n</EVENT>`
  joined by blank lines, then `\n\nNow summarize the events using the rules above.`. `str(event)` is terse: an action
  renders as `ActionEvent (agent)\n  Thought: <text>\n  Action: TerminalAction` (**without the command**), an
  observation as `ObservationEvent (environment)\n  Tool: terminal\n  Result: <output>`, a previous summary as
  `CondensationSummaryEvent (environment)\n  user: <summary>`.
- **Where the summary goes:** a `CondensationSummaryEvent` placed after the kept head; rendered as a user-role text,
  and since it follows the user's task directly (keep_first 2), it was merged into the task's message as a **second
  text part** (`{"content":[{"type":"text","text":"<task>"},{"type":"text","text":"<summary>"}],"role":"user"}`,
  scenario `condense`). With `keep_first=4` it follows the first tool message.
- **Hard context reset:** if the summary request itself is too long, it retries up to 5 times with events cut to
  80% each time.

A rebuild of the Harbor configuration needs none of this; it matters only if the user chooses OpenHands's default
agent (README, For the user 3).
