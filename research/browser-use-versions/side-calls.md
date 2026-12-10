# browser-use 1.0.12: side calls and outbound connections

Every request to the model endpoint besides the agent's turns, and every other connection the package can open.
For the recorded setup (`ChatOpenAI(model, base_url=…)`, a launched local Chromium, mode `default`, judge on,
`ANONYMIZED_TELEMETRY=false`, `BROWSER_USE_NO_UPDATE_CHECK=1`, `BROWSER_USE_AUTO_LOGIN=false`) the model endpoint
sees: the agent's requests, at most a compaction summary per compaction, and the judge (one or two requests).

## To the model endpoint (`POST /chat/completions`, same client, same headers)

| Call | When | Body |
|---|---|---|
| **compaction summary** (`loop.Compaction._compact`) | before an agent request when the projected history is due (`compaction.md`) | `[system: SUMMARY_SYSTEM, user: "<conversation>\n" + json.dumps(plain history, ensure_ascii=False) + "\n</conversation>\n\n" + SUMMARY_PROMPT]`, `max_completion_tokens: 12000`, `reasoning_effort: low` (only when the run sends an effort; none stays none), no tools |
| **judge, cached turn** (`agent/judge.py judge_cached`) | after a run with at least one step, `Agent(judge=True)` (the default) | the run's last request as sent (system, workspace, the projected history, all three tools, `tool_choice: auto` even after a delivery turn, the run's effort) + one user message whose content is a content-part list `[{"text": CACHED_ASK, "type": "text"}]`; backfill applies. Built to hit the provider's prompt cache. The verdict is read from the reply's text: the first `{`… parsed and validated as a `Judgement` |
| **judge, separate** (`judge_run`) | only when the cached turn's reply has no `{`, calls a tool, doesn't validate, or fails | `[system: JUDGE_PROMPT, user: "<task>\n…\n</task>\n\n<agent_trace>\n…\n</agent_trace>\n\n<final_result>\n…\n</final_result>"]`, tool `final_result` (the Judgement schema), `tool_choice: required`, `reasoning_effort: low` (as above). The trace is the **whole transcript** (`result.messages`, not the compacted projection), each message's plain form as JSON lines, strings cut at 5,000 characters, the whole at 120,000 (a fifth from the head, the rest from the tail); the task cut at 20,000 |
| **retries** | an HTTP error: the openai client's 2 retries (same bytes, `x-stainless-retry-count` 1, 2); a transient failure inside a 200: one more per run (browser-use) | the same body |

With `use_vision=True` the judge would also get the final page as a JPEG; not here. The judge never fails a run:
its failure leaves `result.judgement` None. Its usage is added to the run's.

Not in this setup: `ultrafast` mode (no extra requests, but `AX_PROMPT` and page state in cell outputs);
`web_search=True` (`search()` through Browser Use's API); OpenAI Responses models (server-side compaction,
`context_management`); the Browser Use gateway (model aliases, `api.browser-use.com`).

## Other connections (not the model)

| What | Where | Off by |
|---|---|---|
| telemetry (PostHog: agent events, `cli_event`, `report_issue`) | `telemetry/service.py` | `ANONYMIZED_TELEMETRY=false`; the worker gets `BH_TELEMETRY=0` always; `report_issue()` in a cell then answers "Feedback is not available…" / the telemetry-off text without sending |
| update check (PyPI) | `update_check.py` | `BROWSER_USE_NO_UPDATE_CHECK=1` |
| auto-login (Browser Use cloud device login) | `auth.py` | `BROWSER_USE_AUTO_LOGIN=false` (also off in a container unless set to 1) |
| Browser Use cloud browser, gateway, search | `api.browser-use.com` | `Browser('chromium')`, `ChatOpenAI(base_url=…)`, `web_search=False` |
| Chromium's own traffic (component updates, safe browsing, …) | the browser process | the run image's dead proxy (`wrapper.md`) |
| cells' `http_get()` and anything the model's code opens | the worker | the same dead proxy; the pages are local |

Local connections: the parent ↔ worker TCP pipe on 127.0.0.1 (a random port, a token handshake), the worker ↔
browser-harness daemon (a Unix socket), the daemon ↔ Chromium's DevTools websocket on 127.0.0.1.
