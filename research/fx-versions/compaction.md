# fx 0.0.16: compaction

From source at tag `v0.0.16` (`src/core/compactor/`, `core/agent/agent_runtime.zig`, `core/app/app_lifecycle.zig`)
and the board aggregates (`research/board-trajectories/threads/`). Not triggered offline.

## 1. Trigger

- Automatic at **80%** of the window by default (`compactor/settings.zig` `default_percent`, range 10–80; settings
  `auto_compact_percent`, env `FX_AUTO_COMPACT_PERCENT`).
- **Only with a known window:** `window.zig` returns no size when `capabilities.context_window` is null. A configured
  provider has a window only through `model_metadata` in its definition. Harbor writes none, so **as shipped fx never
  auto-compacts** on our route; only manual `/compact` (not headless) and recovery after a provider overflow error
  compact.
- Board (window set by `HFFx`): fires at 214–215k on the 262k models (0.82), 8% / 42% of trials on flint / Ripple,
  rare on 1M windows; resumes at ~32k (0.15).

## 2. The compactor (`compactor.zig` header)

"window.zig chooses what to compact; the newest turns stay unchanged. summarize.zig keeps user messages and final
replies exact, adds the model's notes for the new turns, and gives every turn (M1, M2, …) and tool call (T1, T2, …) a
handle. ledger.zig asks for the notes and reads what the model wrote. lint.zig checks every note and entry against the
saved turns and tool calls … model.zig asks the conversation's model, at its lowest reasoning, with a fallback model.
records.zig saves the M, T and L records and searches them."

So the summary request is a model call on the same provider and model ("lowest reasoning", which on this route sends
no effort anyway), with a fallback model if it fails; its exact bytes were not derived (phase 2: provoke with a small
`model_metadata.context_window`). Board: the summary appears as an in-thread call (4.6k tokens out on Ripple, 20k on
flint), rarely after a rejected request (0–2%).

## 3. Afterwards

A saved checkpoint (`checkpoint.zig`, format `fx-compactor-v1`) replaces the older turns; the model reads its text in
their place (`checkpoint.modelText`), with the newest turns kept verbatim. Records (M/T/L) stay searchable on disk;
`read_tool_result` reaches old tool outputs by handle.

## 4. For the rebuild

A sixth compaction shape for the `docs/gaps.md` row: exact user messages and final replies, model-written notes per
turn, record handles, newest turns verbatim. Out of reach for a first recording run unless the window is configured.
