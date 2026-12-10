# Code Puppy 0.0.971: side calls

Every capture (`text`, `tools`, `subagent`, `compact2`, `errors`) logged its connections in the jail; with
`drivers/sitelog` on `PYTHONPATH` every host lookup was logged too.

## To the model endpoint

| Request | When | Process |
|---|---|---|
| main-agent turn | each step | the `code-puppy` process |
| sub-agent turn | while `invoke_agent` runs (or in the background with `background: true`) | same process, same client settings, own messages and tools |
| compaction summary | when the history passes 85 % of the window (`compaction.md`) | same process; non-streamed, minimal body |

Nothing else: **no title** (the `session_namer` plugin names sessions only after `post_autosave`, which headless
`persist_named_session` deliberately skips; checked: one request in `text`), no model list, no probe, no token count,
no request after the last reply. `btw` side questions and `auto_continue`/`wiggum` are interactive features.

A background sub-agent (`invoke_agent(..., background=true)`) keeps sending after the main turn ends; in a headless
run the process exits when the main run returns and `background_agents`' shutdown hook cancels them, so such requests
can race Harbor's teardown (not provoked here).

## Retries (bodies identical; only `x-stainless-retry-count` changes)

1. **Code Puppy's transport** (`http_retry.py`): 429, 502, 503, 504 → up to 5 retries, waits 1, 2, 4, … s or
   `Retry-After` (prints "HTTP retry: 429 received. Waiting 1.0s (attempt 1/5)").
2. **OpenAI SDK** (`max_retries` 2): 408, 409, 429, 5xx and connection errors, 0.5–8 s jittered (`x-stainless-retry-count`
   1, 2).
3. **Run-level streaming retries** (`agents/_runtime.py`, `retry_profiles.py`): a stream that fails mid-way with a
   transient error re-runs the step from a checkpoint (exponential, equal jitter, 1–30 s, profile "balanced").

Seen: 500 → SDK retry after 0.44 s; 429 → transport retry after 1.0 s; 400 → the run ends ("Error executing prompt:
status_code: 400 …"), exit 0, no usage file (Harbor's guard then fails the trial).

## Outside the endpoint

- **PyPI version check** at start-up: `GET https://pypi.org/pypi/code-puppy/json` (httpx, 5 s timeout) on a daemon
  thread (`version_checker.default_version_mismatch_behavior`); prints "Current version" and, if newer, an update
  notice. No auto-update. Off with `NO_VERSION_UPDATE=1`. In the jail: "Error fetching version: [Errno -3] Temporary
  failure in name resolution".
- **No telemetry by default:** `logfire_instrumentation` only sends with a Logfire write token
  (`send_to_logfire="if-token-present"`); none is set. `models.dev` is fetched only by `/add_model`-style commands
  (bundled `models_dev_api.json` otherwise).
- Start-up writes to `~/.code_puppy` (25 "flux commands", plugin skills, config defaults appended to `puppy.cfg`,
  autosave directory): local only.
