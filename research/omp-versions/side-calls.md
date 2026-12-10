# omp 19.2.1: requests other than the main loop's

Seen in the captures unless marked [source]. pi 1.5.2 sends none of these in print mode; omp sends three kinds to the
model endpoint (title + card, compaction handoffs, retries) and a few to other hosts.

## 1. Title and title card, on every `todo` `init`

`title.refreshOnReplan` (default true) refreshes the session title after each `todo` call with `op: "init"` (a
"replan"), even in print mode, where `autoTitle` (the first-message title) is off (`main.ts`: `autoTitle =
isInteractive`). `PI_NO_TITLE=1` or `--no-title`, or `title.refreshOnReplan: false`, turns it off
(`session/agent-session.ts` `#scheduleTitleRefresh` → `#refreshTitle` → `#retitle`, then `#cardTitle`).

Two requests, one after the other, **in the background** while the main loop goes on (in run `s2` the title went out
between main requests 2 and 3; the card after main request 4):

| | Title (`s2` request 3) | Card (`s2` request 6) |
|---|---|---|
| system | `prompts/system/title-system.md` ("You name coding-agent sessions. Write a 3-6 word title …") | `prompts/system/title-card.md` ("You head coding-agent session titles with a small card. …": an emoji and a 1–6 letter code) |
| user | a `<chat>` digest: `<user>\n<task>\n</user>` and each assistant turn so far as `<assistant>\n<text>\n\n<think>\n<reasoning>\n</think>\n</assistant>` (`#buildReplanTitleContext`) | `<user>\n<the title the first request returned>\n</user>` |
| body | `model, messages, stream: true, stream_options, store: false, temperature: 0, max_completion_tokens: 1024, reasoning_effort: "minimal"` (no tools) | same keys and values |
| `x-session-id` | **a second UUIDv7**, not the main session's (`#resolveTitleProviderSessionId`), shared by title and card | same as the title's |
| model | the `tiny`/`commit`/`smol` role candidates, else the session model (`getTitleModels`); with one custom model: that model | same |

The card request goes out only if the title request returned a title (`<title>…</title>` parsed) and `title.icons`
is not `boring`; its reply is parsed for `<title>EMOJI CODE</title>`. Neither result reaches the model's context. In
`s2` the card took the stub's next scripted reply (the stub had no match for the card prompt), which shows the card
request is not conditional on its own reply.

Timing matters for the rebuild: both requests race the main loop, and the card depends on the title's **reply**, so a
replay must serve them from the recording, not regenerate them.

## 2. Compaction: speculative and blocking handoffs

See `compaction.md`. Every handoff request carries `x-session-id: <main session id>:side:<16 hex>` (a new suffix per
request). Speculative ones run **concurrently** with the main loop once the context passes `threshold − lead`; in run
`s5` four handoff requests went out among seven main requests, two of them while a main request was in flight.

## 3. Retries and nudges (same session, same endpoint)

These are main-loop requests with an extra user message, not separate calls (`request-assembly.md`), listed here
because Fausth's engine would not send them on its own:

| Trigger | Message appended (role `user`, one text part) | Cap |
|---|---|---|
| reasoning-only or empty `stop` (no text, no call) | `unexpected-stop-retry.md` when the turn has signed reasoning (KIT's streamed reasoning counts as signed: `thinkingSignature: "reasoning_content"`); `empty-stop-retry.md` otherwise | 3 each |
| `length` stop with only reasoning | `length-stop-retry.md` ("Previous response hit the 16384-token output limit while still reasoning; it was discarded unseen …"); the cut reply is **dropped** from history | 3 |
| a stopped turn with visible text | none in the default `features.unexpectedStopDetection: mechanical`; `smart` would ask the `judge` role first (a side request) | |
| the same call 5 times with identical arguments | `tool-call-loop-redirect.md` (`<system-interrupt reason="tool_call_loop_detected">`) | `model.toolCallLoopGuard.threshold` 5, `wait` exempt |
| near-identical reasoning or replies | `thinking-loop-redirect.md` | `model.loopGuard.*` |
| provider rejected a malformed function call; stream dropped mid-reply | `malformed-function-call-retry.md`; `stream-stall-continue.md` | 3 each |
| final answer while todo items are open | `<system-reminder>\nYou stopped with N incomplete todo item(s):\n- <phase>\n  - <task>\n\nPlease continue working on these tasks or mark them complete if finished.\n(Reminder k/3)\n</system-reminder>` [source: `todo-tracker.ts` `checkCompletion`] | `todo.remindersMax` 3 |
| 12 file mutations since the todo list was last touched, items open | `mid-run-todo-nudge.md` [source] | 2 per cycle (`todo.midRunNudges: capped`) |
| final answer while `&`/`nohup` processes started by bash still run | `leftover-processes.md` (pids, ages, commands) [source] | |

HTTP-level retries (`retry.maxRetries` 10, base 500 ms, max 300 s) re-send the same body [source].

## 4. Subagents (`task`)

A `task` call runs whole child sessions in-process (`subagent-system-prompt.md`, their own tools and user prompt;
`task.maxConcurrency` 32). Each child is a session of its own with its own `x-session-id` and its own side calls
(title refreshes are skipped for headless subagents). Not captured; phase 2's scripted check should provoke one.

## 5. Other hosts (not the model endpoint)

At start the binary resolves catalog and provider hosts in the background (DNS seen in the jail log; all refused):
`catalog.stencil.so`, `hyper.charm.land`, `coding-intl.dashscope.aliyuncs.com`, `api.kilo.ai`, `api.venice.ai`,
`api.commandcode.ai`, `zenmux.ai`. These are model-catalog refreshes; they do not change the request bytes in our
captures (the jail refused them and the bodies match across runs). In a Terminal-Bench container with network they
would succeed and could change **which compat rules** apply only if a refreshed catalog names our host or model
(it does not know `kit.glm-5.3-flash` at a private proxy). Not sent in print mode: the update check (interactive
only), Spotlight (`spotlight.experiment.enabled: false`), auto-QA pushes (`dev.autoqaConsent: unset`), the advisor
(`advisor.enabled: false`), memory backends (`memory.backend: off`). `web_search` (`web_search.enabled: true`), if the model
calls it, goes to search providers, not to the model endpoint: keyed ones (Exa, Brave, Perplexity, …) need
credentials we don't give, but keyless engines are registered too (DuckDuckGo, Mojeek, Startpage, Ecosia, a public-web
scraper) [source: `web/search/provider.ts`], so a call can reach the public web from the container and its result
text depends on the live web. A rebuild serves it from the recording's tool result (Terminal-Bench tasks rarely need
it); the wrapper could also leave the tool out (`--tools`), which changes the tool list and the prompt.

`--offline` restricts auxiliary services to the active model's provider; the wrapper could pass it to make sure no
auxiliary model call leaves for another host (none was seen).
