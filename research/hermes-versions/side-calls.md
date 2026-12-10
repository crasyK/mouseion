# Hermes Agent 0.22.6: requests that are not main-loop model calls

Source: tag `v0.22.6`; Harbor 0.27.0 for the process layout. Ground truth for 0.22.1: the board trial
`20261109-165232-glm-5-3-flash-full-low-9d42/terminal-bench-2.1/regex-log__jqWymMe` in
`data/board-samples/` (its `hlb-meter.jsonl` lists every request with path, size and status; `hlb-record.jsonl` keeps
the message texts). "Verified" below means reproduced from the tag's code with the OpenAI SDK writing into an
in-process `httpx.MockTransport` (nothing left the machine), and, where stated, matched byte-for-byte in size against
the board's meter. Main-loop requests are in `request-assembly.md`, the compaction summary request in
`compaction.md`.

## 0. Who sends what in a Harbor trial

A Harbor trial runs three Hermes processes against the same `HERMES_HOME=/tmp/hermes` (`harbor.md`):

1. **CLI** `hermes --yolo chat -q … -Q`: a thin client. It resolves credentials, opens a websocket to the gateway and
   prints the answer (`hermes_cli/cli_single_query.py:473-536`, `hermes_cli/cli_agent_setup_mixin.py:646-761`).
2. **Gateway daemon** (`python -m hermes_cli.main gateway run --quiet`, spawned by the CLI,
   `hermes_cli/gateway_runtime_start.py:43-60`): builds the `AIAgent`, runs the turn, the tools, the title thread and
   any compaction. It exits after 600 s idle (`gateway/run_idle_exit.py:32`, per `memory.md`), so it can still be
   running when the CLI has exited.
3. **Export** `hermes sessions export …` (Harbor's `finally` step).

Each process has its own in-memory caches; the `/models` disk memo is skipped for local endpoints (below), so every
process that needs model metadata asks again.

## 1. Model-list and server-type probes (the board's ~19 per trial)

All go to the **model endpoint's host** with `Authorization: Bearer <key>` (`agent/model_metadata.py:434-437`).

### 1a. Server-type waterfall (`detect_local_server_type`, `agent/model_metadata.py:723-781`)

Runs only when the base URL is not a known hosted provider (`_infer_provider_from_url` is `None`). With
`base = <base_url without trailing />`, `server_root = base` minus a trailing `/v1` (`:539-542`) and
`lmstudio_root = base` minus `/api/v1`, `/api` or `/v1` (`:530-536`), it sends, each with a 2 s timeout and stopping
at the first verdict:

| # | Request | Counts as | Body check |
|---|---|---|---|
| 1 | `GET <lmstudio_root>/api/v1/models` | LM Studio | any 200 |
| 2 | `GET <server_root>/api/tags` | Ollama | 200 and `"models"` in JSON |
| 3 | `GET <server_root>/v1/props`, then `GET <server_root>/props` if not 200 | llama.cpp | `default_generation_settings` in body |
| 4 | `GET <server_root>/version` | vLLM | 200 and `"version"` in JSON |

That is the board's opening sequence exactly: `/api/v1/models`, `/api/tags`, `/v1/props`, `/props`, `/version` (all
404 from the board's meter), then `/v1/models` (200). The verdict is cached per process: 3600 s when a server type was
found, **300 s when none was** (`_ENDPOINT_PROBE_FAILURE_TTL_SECONDS`, `:86`), never on disk when negative. A connect
timeout "blackholes" the host for 30 s and skips the rest (`:90`, `:771-775`).

### 1b. `/models` (`fetch_endpoint_model_metadata`, `agent/model_metadata.py:1027-1083`)

`GET <base>/models` (then `GET <base without /v1>/models` if the first fails; stops on 401/403), timeout (5, 10). For a
local endpoint the waterfall above runs first (`:1049-1055`). Cached per process for **300 s**
(`_ENDPOINT_MODEL_CACHE_TTL`, `:76`); non-local endpoints also get a 300 s disk memo
(`cache/endpoint_model_metadata.json`), **local endpoints do not** (`:1038`).

**Local** (`is_local_endpoint`, `:681-711`) covers loopback, RFC 1918, link-local, unqualified host names, `*.local`
and **the Tailscale CGNAT range (100.64/10)**. The board's `http://127.0.0.1:8787/v1` and Mouseion's recording proxy
`http://192.0.2.1:8788/r/<trial>/v1` are both local. For the proxy the probe paths are therefore
`/r/<trial>/api/v1/models`, `/r/<trial>/api/tags`, `/r/<trial>/v1/props`, `/r/<trial>/props`, `/r/<trial>/version`,
then `/r/<trial>/v1/models`.

### 1c. Ollama `/api/show`

`POST <server_root>/api/show` with `{"name": "<model>"}` (`_query_ollama_api_show_uncached`, `:1485-1500`), when the
window was not found in `/models` (custom-endpoint resolution step 2b, `:2062-2066`). The board saw it in 43% of
trials. Tool listing in the gateway triggers it too: `model_tools._resolve_active_context_length` (the tool-search
gate, `model_tools.py:549-604`) resolves the window, and an audit-hook trace of that call in the offline driver
(network blocked at the socket) showed one `/models` fetch and one `/api/show` POST being attempted.

### 1d. Why `/v1/models` comes back every ~5 minutes

After each main response Hermes prices the usage: `turn_usage` → `estimate_usage_cost` → `get_pricing_entry` →
`fetch_endpoint_model_metadata(base_url)` (`agent/turn_usage.py:232`, `agent/usage_pricing.py:575-597, 690-705`). The
300 s cache makes that a refetch on the first response after each 5-minute window: the board's "lazy re-poll, median
315 s apart". For a local endpoint whose server type stayed unknown, the same call re-runs the waterfall (1a) once its
300 s negative verdict expires. That is inferred from source (the call chain and TTLs), consistent with the board's
pattern (6.7 `/v1/models` per trial, the rest waterfall probes), not traced on a live run. Other callers of the same
functions: the window resolver at agent start (compaction, `compaction.md`), the tool-search gate (1c), the vision
router (`agent/image_routing.py:248-251`, Ollama check), and auxiliary routing.

### 1e. The closing `/v1/models`

The board's last request (1 s after the title call) is a `/v1/models`. Most likely it comes from Harbor's
`hermes sessions export` process (a new process with a cold cache, local endpoint so no disk memo). Not verified: the
export path's call to model metadata was not traced.

### For the recording proxy

`proxy/recorder.py` answers 404 without recording anything outside `/r/<id>/v1/...` (`:86-97, 116`), so probes 1, 2,
3b (`/props`), 4 and `/api/show` are refused and unrecorded, while `/r/<id>/v1/props` and `/r/<id>/v1/models` are
forwarded to the upstream. A wire-identity verdict needs the recorder to log the refused ones too, and the replay must
answer them the same way (Hermes caches a 404-only verdict for 300 s, which sets when the waterfall repeats).

## 2. The title call (verified: byte size equals the board's)

**When.** `maybe_auto_title` runs at the start of a turn (`agent/turn_context.py:230-270`). For a self-hosted main
route (`custom`, `custom:<name>`, `lmstudio`, `local`) with no separate title endpoint configured,
`title_upgrade_must_wait_for_turn` is true (`agent/title_generator.py:180-206`): the upgrade thread is left unstarted
and `finalize_turn` starts it once the turn is over (`agent/turn_context.py:275-282`,
`agent/turn_finalizer.py:700-701`). A Terminal-Bench run is one turn, so **the title request goes out after the last
main reply**, from a daemon thread in the gateway, while the CLI prints the answer and exits. That matches the
board: trailing in 73% of trials. It is sent at most three times per session (on later turns only while the title is
still a placeholder, `maybe_auto_title`, `:736-799`); a one-shot run has one turn, so once. Why ~20-27% of board
trials have no title call is not verified (the gateway thread racing Harbor's teardown is the obvious candidate).

**Body** (`generate_title`, `agent/title_generator.py:471-532`; `call_llm(task="title_generation")` →
`_build_call_kwargs`, `agent/auxiliary_client.py:6617-6700`):

- `POST <base_url>/chat/completions`, **not streamed**, same model and base URL as the main loop ("auto" auxiliary
  route = main runtime).
- Keys in order: `messages`, `model`, `reasoning_effort`, `response_format`.
- `messages`: `[{"role": "system", "content": <title prompt>}, {"role": "user", "content": <first 1000 chars of the
  opening message>}]` (`MAX_TITLE_INPUT_CHARS = 1000`; control wrappers such as `<system-reminder>` are stripped
  first, `build_title_input`, `:307-331`).
- `reasoning_effort: "none"` (`reasoning_config={"enabled": False}` → the custom profile's top-level
  `reasoning_effort: "none"`, `plugins/model-providers/custom/__init__.py:56-84`). The board's metering proxy
  raised it to the run's effort; Mouseion's recorder does not rewrite.
- `response_format`: `{"type": "json_schema", "json_schema": {"name": "session_title", "strict": true, "schema":
  {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"], "additionalProperties":
  false}}}` (`_TITLE_RESPONSE_FORMAT`, `:119-124`), passed via `extra_body`.
- **No `max_tokens`**: `TITLE_MAX_TOKENS = 512` is passed but `_forwards_max_tokens` drops it for a custom endpoint
  (`auxiliary_client.py:6468-6487`). No temperature (`temperature=None`), no tools, no `stream_options`.

Check: rebuilt for the board's 0.22.1 trial (model `zai-org/GLM-5.3-Flash:zai-org`, the board's task text) this body
is **2354 bytes, the meter's `req_bytes` exactly**; with `max_tokens` it would be 2371, without `response_format`
2142. The 0.22.6 code path is the same (`_TITLE_PROMPT_TEMPLATE`, `_forwards_max_tokens` and
`auxiliary_structured_output.py` unchanged; `_build_call_kwargs` only adds a data-use argument). For
`kit.glm-5.3-flash` on regex-log: 2342 bytes.

**The title prompt** (system message, verbatim; `_LANGUAGE_RULE_MATCH_USER` unless
`auxiliary.title_generation.language` is set):

```text
You name chat sessions. Given the user's opening message, write a title that lets them find this conversation again in a list.

Rules:
- 3 to 7 words, sentence case (capitalize only the first word and proper nouns).
- Name what the user wants DONE, not that they asked a question.
- Keep technical terms, filenames, numbers, and error codes exact.
- Drop filler words: the, this, my, a, an.
- No trailing punctuation, no quotes, no tool names, no 'Title:' prefix.
- Never answer the message. Name it.
- Always produce something, even for a bare greeting.
- Write the title in the same language as the user's message.
Good: {"title": "Fix login button on mobile"}
Good: {"title": "Postgres connection pool exhaustion"}
Good: {"title": "Friendly greeting"}
Too vague: {"title": "Code changes"}
Too long: {"title": "Investigate and fix the issue where the login button does not respond on mobile devices"}

Reply with JSON only: {"title": "..."}
```

(The board's `hlb-record.jsonl` shows this prompt without its blank lines because that record drops lines it has
already seen; the 2354-byte match confirms the blank lines are sent.)

**Switches:** `auxiliary.title_generation.enabled: false` (no title at all) or `model_upgrade_enabled: false` (keep
the instant derived title, no request) (`:161-178`). The answer only sets the session title; it never enters the
conversation.

## 3. Other model-endpoint requests

| Request | When | In a Harbor one-shot trial | Where documented |
|---|---|---|---|
| Compaction summary | context above the trigger | rare (1M-class windows) | `compaction.md` |
| Compaction feasibility check | agent start | no request in the default route (checks config only) | `compaction.md` |
| `delegate_task` children | model calls `delegate_task` | separate conversations with their own system prompt and tools (board: 1.1% of trials); one-shot caps children per session (`agent/oneshot_footprint.py`) | not rebuilt here |
| `vision_analyze` auxiliary call | model calls `vision_analyze` and the main model is not treated as vision-capable | one `task="vision"` request with the image, to the main endpoint ("auto" route) | `tool-results.md` §4.8 |
| Background memory/skill review | after a turn | **off**: finite (`-q`) turns disable it (`agent/background_review.py:228-251`) | `memory.md` |
| Smart approvals (`task="approval"`) | flagged command in `approvals.mode: smart` | off: `--yolo` | `tools/approval_smart.py:88-130` |
| Micro-compaction | between turns | off by default | `agent/micro_compaction.py:1-5` |
| Length/stream recovery re-sends | a reply cut at `length` or a broken stream | same endpoint, main-loop shape with a nudge or a boosted `max_tokens` | `request-assembly.md` §7 |

## 4. Requests to other hosts

Not model-endpoint traffic, so not seen by the recording proxy (they go out directly, or through `HTTPS_PROXY`).
Listed for completeness; schedules not traced.

- **Release check** (`hermes_cli/source_releases.py`: `https://hermes-assets.nousresearch.com`, `api.github.com`):
  attempted in the scratch driver while syncing bundled skills / loading tools ("Could not resolve the stable source
  release"), so a Hermes start in a container with internet access will contact it. A plugin update check runs in the
  gateway (`memory.md`).
- **models.dev** (`agent/models_dev.py:27`, `https://models.dev/api.json`): catalog for windows, capabilities and
  pricing; a bundled snapshot answers offline (the driver resolved GLM-5.3-Flash windows with the network blocked).
- **OpenRouter `/models`** (`fetch_model_metadata`) only for OpenRouter routes.
- **Shared metrics** (`hermes_cli/observability/shared_metrics_send_config.py:15`,
  `https://telemetry.nousresearch.com/v1/telemetry`): opt-in; the consent offer is skipped for `-q`
  (`shared_metrics_consent.py:167-190`); the installer writes a pending install note under
  `$HERMES_HOME/telemetry/shared_metrics/pending_installs` (`scripts/install.sh:145`). Whether anything is sent
  without consent was not verified.
- **Keyless web search/extract** (Parallel free tier) only when the model calls `web_search`/`web_extract`.

## 5. 0.22.1 → 0.22.6

Same: the waterfall, TTLs and local-endpoint rule, the title prompt, body and timing rule. The title body differs only
through the model name. The CLI→gateway split already existed in 0.22.1 (the board's session row carries
`source: oneshot`, a gateway session key and `title_source: llm`).

## 6. Not verified

- Live behaviour of any of this: no Hermes process was started.
- Which process sends the opening waterfall (CLI credential check, gateway agent build, or both) and whether a second
  waterfall follows from the second process (the board shows one at the start).
- That the closing `/v1/models` comes from `hermes sessions export`.
- That per-response pricing is the only source of the 5-minute `/v1/models` polls.
- Release-check, plugin-update and telemetry schedules.
