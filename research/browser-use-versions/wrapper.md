# browser-use 1.0.12: the run wrapper (instead of Harbor)

Harbor 0.27.0 has no browser-use adapter, and Terminal-Bench's world (a shell in a task container) isn't
browser-use's. The recording runs it as its README shows a Python user doing it, inside a container built for the
run (`runs/2026-12-10-browser-use-rec1/`).

## What the user's brief fixes

| Setting | Value | Why it matters for the bytes |
|---|---|---|
| model | `ChatOpenAI('kit.glm-5.3-flash', base_url=<proxy>/r/<trial>/v1, api_key=<proxy key>)` | Pydantic AI's `OpenAIChatModel`, provider `openai`: Chat Completions, not streamed; no reasoning effort sent; no known context window (compaction by characters only) |
| browser | `Browser('chromium', headless=True)`: a fresh local Chromium that browser-use launches (`--headless=new --window-size=1440,900`, `--no-sandbox` in a container, a fresh profile) | `LOCAL_PROMPT` joins the system prompt; downloads in `workspace/downloads` |
| vision | `use_vision=False` | no image in any request; a screenshot becomes a text note; no final screenshot for the judge |
| telemetry | `ANONYMIZED_TELEMETRY=false` | nothing to PostHog; `report_issue()` answers without sending |
| cloud | none (no `BROWSER_USE_API_KEY`, `BROWSER_USE_AUTO_LOGIN=false`, `BROWSER_USE_NO_UPDATE_CHECK=1`) | no gateway, no cloud browser, no login prompt, no PyPI check |

Left at browser-use's defaults: `max_steps` (set by the wrapper: 25), `timeout` 1700 s, judge on, mode `default`,
`max_context_chars` None, no secrets, no domain lists, no web search, highlight overlay on (it lives in the page's
overlay, never in text the model reads), cell timeout 120 s.

## What the wrapper adds, and why

- **A workspace at a fixed path** (`/out/workspace`): its JSON-quoted path is in every request (the workspace
  message); a fixed path makes requests of different trials comparable and the path ASCII (NOTES.md gap 1).
- **The offline world**: MiniWoB++ pages served on 127.0.0.1:8000 by `serve_miniwob.py`, a fixed problem per task
  (seeded), no 10-second episode timer; the reward logged outside the model's view. Proxy variables to a dead port
  keep Chromium's background traffic and cells' `http_get` offline; a socket guard in the parent refuses and logs
  anything but the loopback and the recording proxy.
- **The world log** (decision 32, `raw-output-cut.md`): observers on `Repl._call`, `Repl.call`,
  `loop.check_delivery` (parent) and `traceback.format_exception` inside `worker._error`, `helpers._send` (worker,
  through `sitecustomize` on `PYTHONPATH`). They change no argument, return value or order. Visible to the model's
  code only as an extra `sys.path` entry and `PYTHONPATH` in the worker's environment.
- **No Harbor-style install step**: the image pins everything (hash-checked lock, base image digest, a Debian
  snapshot for Chromium and fonts, MiniWoB++'s files by sha256).

## What can't be pinned

The clock: the cell timeout (`min(120 + grace, time left)`), the time-budget delivery (not reached in 25 steps of
short pages unless the model is very slow), the request timeout in `x-stainless-read-timeout`, the settle loop
inside helpers. Each appears in the recording or the world log, and the replay reads it from there.
