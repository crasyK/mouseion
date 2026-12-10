# Recording proxy

`recorder.py` sits between a harness and its model and keeps every call byte for byte. Stdlib Python, no installs.
It also translates the two API formats a Chat-Completions-only upstream doesn't serve (OpenAI Responses, Gemini
generateContent) to Chat Completions and back. Tests: `python3 -I proxy/test_recorder.py` (tests whose fixtures sit in
an entry's research folder that isn't checked out are skipped). Opt-in overflow answer for overflow-only compaction:
"Overflow mode" below.

- **Clients** use `http://<proxy host>:8788/r/<recording id>/v1` as their OpenAI base URL and the proxy's client key.
  Each recording id gets its own `recordings/<id>.jsonl`; use one id per run. Ids start with a letter or digit
  (`[A-Za-z0-9][A-Za-z0-9._-]*`); a leading `_` is the proxy's own (`_root`).
- **Upstream:** any Chat Completions endpoint. Mouseion's recordings were made against KIT's KI-Toolbox (`kit.*`
  models, `https://ki-toolbox.scc.kit.edu/api/v1`) and, for the specialized entries, OpenRouter through a second
  instance of this proxy. The upstream key is read from an environment variable (optionally loaded from an env file)
  and never written anywhere.
- **A line per call:** `seq`, `ts`, `method`, `path`, `req_headers` (no Authorization), `req_text` (the exact body),
  `status`, `resp_headers`, `resp_text` (the exact body: the whole event stream for a streamed call), `ttfb_s`,
  `latency_s`, and `error` or `client_disconnected` when something broke; `url_path`, the whole path after `/r/<id>`
  (`/v1/chat/completions`), since `path` drops the `/v1`.
- **Probes outside `/v1`** (Hermes asks `/api/tags`, `/props`, `/version`, `/api/v1/models`, `POST /api/show`, … to
  learn the server type): with a good key they are answered 404 by the proxy, not forwarded, and recorded with
  `answered_by: "proxy"` and `path` = the whole path. `/v1/props` and `/v1/models` are under `/v1` and go upstream. A
  request with no key or a wrong one gets 401 and is never forwarded, but it is recorded too (`answered_by: "proxy"`,
  `auth: "missing"` or `"wrong"`): Hermes sends its first server-type probes without a key.

Configuration in this repo's scripts and docs: `$MOUSEION_SECRETS` is the folder that holds key files (the proxy's
client key `mouseion-proxy-key.txt`, OpenRouter's `openrouter.env`), `$UPSTREAM_ENV_FILE` an env file that sets the
upstream key, and the documentation addresses `192.0.2.1` (the proxy's host), `192.0.2.2` (a model gateway) and
`192.0.2.3` (the machine that ran the harnesses) are placeholders (RFC 5737) for your own.

```bash
python3 -I proxy/recorder.py --listen 127.0.0.1:8788 --listen 192.0.2.1:8788 \
  --upstream https://ki-toolbox.scc.kit.edu/api/v1 --upstream-key-env KIT_AI_API_KEY \
  --env-file $UPSTREAM_ENV_FILE --key-file $MOUSEION_SECRETS/mouseion-proxy-key.txt --out recordings
```

KIT streams reasoning as `reasoning_content`. To keep it running as a user service:

```bash
systemd-run --user --unit=mouseion-recorder --working-directory="$PWD" \
  -p StandardOutput=append:$PWD/recordings/recorder.out -p StandardError=append:$PWD/recordings/recorder.out \
  /usr/bin/python3 -I proxy/recorder.py --listen 127.0.0.1:8788 --listen 192.0.2.1:8788 \
  --upstream https://ki-toolbox.scc.kit.edu/api/v1 --upstream-key-env KIT_AI_API_KEY \
  --env-file $UPSTREAM_ENV_FILE --key-file $MOUSEION_SECRETS/mouseion-proxy-key.txt --out recordings
```

Stop: `systemctl --user stop mouseion-recorder` (the proxy writes every call still open before it exits, marked
`proxy_shutdown: true`).

**Client keys (since 2026-11-26):** the client key is accepted in any of `Authorization: Bearer`, `x-api-key`
(Anthropic SDKs), `x-goog-api-key` (Google's), `api-key` (Azure's) or a `?key=` query parameter. None of them is ever
recorded or forwarded (a `?key=` is removed from the recorded and forwarded path); `key_in` in an entry names the
header when it wasn't `Authorization`. Upstream always gets `Authorization: Bearer <upstream key>` (KIT accepts it on
`/v1/messages` too).

## Overflow mode (opt-in, since 2026-12-08)

For harnesses that compact **only after a provider error** (Junie 4171.6; Prime Agent 0.10.5 mid-run), the proxy can
answer an over-long request itself, as a provider would. It is per recording and set in the base URL, so the running
service needs no config and other recordings are never affected:

```
http://<host>:8788/r/<id>/_overflow/<N>/v1        # N: the limit in estimated prompt tokens, 1–999,999,999
```

- **Which requests:** only `POST …/v1/chat/completions` of that recording. Any other route (models, embeddings,
  Responses, Gemini) is forwarded as without the mode.
- **The estimate:** `ceil(bytes of the whole request body / 4)` (messages, tools and all parameters, UTF-8). Crude on
  purpose: it is computable from the recorded `req_text` alone, so a replay can tell which request was refused and
  why. It is **not** KIT's count (GLM averages ~3.2 chars per token on code), so pick N from the request bytes.
- **Over N:** the request is not forwarded. The proxy answers `400` with OpenAI's own shape and wording:
  `{"error": {"message": "This model's maximum context length is N tokens. However, your messages resulted in M
  tokens. Please reduce the length of the messages.", "type": "invalid_request_error", "param": "messages", "code":
  "context_length_exceeded"}}` (Junie's `ContextOverflowDetector` and Prime's overflow patterns both match
  `context_length_exceeded`). Streamed requests get the same plain JSON 400, as OpenAI answers them.
- **Recorded** like any proxy answer: `answered_by: "proxy"`, `status: 400`, the body in `resp_text`, plus
  `proxy_overflow: {limit, estimate, estimate_rule}`.
- **Every other request** of the recording (at or under N) is forwarded and recorded exactly as without the mode: the
  `/_overflow/<N>` segment is removed before anything else, so it appears in no `path`, `url_path` or upstream URL.
- A request after a compaction that is still over N is refused again (as a provider would).
- Tests: `test_overflow_mode` in `test_recorder.py`.

The running service has the code only after a restart (`systemctl --user stop mouseion-recorder`, then the
`systemd-run` command above). Restart only while no recording is in flight.

## Since 2026-11-26 (evening): translation and more of the wire

The previous version is `recorder.py.bak-2026-11-26`. Everything above still holds; entries of plain Chat
Completions and Messages calls are unchanged.

### Routes

| Request | What the proxy does | Recorded in |
|---|---|---|
| `POST /r/<id>/v1/responses` | **Responses → Chat Completions** at KIT and back (Codex 0.162.1, Muse Code 1.4.25, Trae Agent) | `<id>.jsonl`, `translated: "responses"` |
| `POST /r/<id>[/v1]/v1beta/models/<model>:streamGenerateContent?alt=sse`, `…:generateContent` | **generateContent → Chat Completions** and back (Gemini CLI 0.71.1, Antigravity CLI 1.5.18); both base URLs work, with or without `/v1` | `<id>.jsonl`, `translated: "gemini"` |
| anything else under `/r/<id>/v1/` (any method, `HEAD` included, query strings such as `?beta=true` kept) | forwarded unchanged, as before | `<id>.jsonl` |
| `/r/<id>/…` outside `/v1` (incl. Claude Code's `HEAD /r/<id>`) | answered 404 by the proxy (the probe rule above) | `<id>.jsonl` |
| `GET /muse-code/models` at the root (Muse's catalog, with the key) | answered `{"data":[]}` by the proxy (Muse won't start without a catalog; a choice made while researching Muse Code) | `_root.jsonl` |
| anything else at the root (Grok Build's keyless `GET /`, a bad recording id) | answered 404 by the proxy, never forwarded | `_root.jsonl` |
| `/v1/…`, `/v1beta/…` without `/r/<id>` | as under `/r/<id>/` | `default.jsonl` |

**`_root.jsonl` has no trial attribution:** a request at the root names no recording id, so its entry carries only
`ts`, `client` (address:port), the headers (user agent; Muse's `x-client-id`) and `auth` (`ok`, `missing`, `wrong`).
To assign one to a trial, match its time and address with the trial's first `/r/<id>/` request; with several trials
running at once from one host that is ambiguous.

`POST …/responses/input_tokens` (MiniMax Code's keyed probe) and other Responses paths (`/responses/compact`, a
WebSocket attempt as `GET /responses`) are **forwarded as they are** (KIT answers them 404/405, recorded as shipped):
no harness researched so far needs an answer there (MiniMax goes on after the error). `POST /v1/embeddings`
(OpenClaw's memory search) is forwarded as it is; KIT answers `text-embedding-3-small` with 500 `Internal Server
Error` (checked 2026-11-26).

### A translated entry

| Field | What |
|---|---|
| `req_text` | the harness's own request body, byte for byte (what `tools/verify.py` and replays read) |
| `resp_text` | exactly what the harness received: the Responses or Gemini event stream the proxy wrote, or its JSON body |
| `translated` | `"responses"` or `"gemini"` |
| `upstream_path` | `/chat/completions` |
| `upstream_req_text` | the Chat Completions body sent to KIT (always `stream: true` with usage) |
| `upstream_status`, `upstream_resp_headers`, `upstream_resp_text` | KIT's status, headers and raw answer (its SSE) |
| `status`, `resp_headers` | what the harness got (KIT's status passes through; errors are rewritten into the client API's error shape) |
| `translation_notes` | only when something had no Chat Completions equivalent and was dropped (e.g. Codex's hosted `web_search`) |

No key is in any field (client keys are stripped as above; KIT's key exists only in the upstream request headers,
which are not recorded).

### Responses ↔ Chat Completions

To KIT: `instructions` → a first `system` message; input messages keep their role (**`developer` kept**: KIT renders
it exactly as `system`, checked 2026-11-26: same answer, same prompt token count); one content part → a string,
several → a list of text parts (KIT accepts lists). Consecutive `reasoning` + assistant `message` + `function_call`
items → **one assistant message**: `reasoning_content` = the reasoning items' `reasoning_text` (else their summary),
`content` = the message text, `tool_calls` = the calls with `arguments` unchanged and `call_id` as the id;
`function_call_output` → a `tool` message. **Reasoning goes back to KIT when the harness sends it back** (Codex and
Muse do; Trae drops it itself): the harness chose to keep it, so the model sees it. `encrypted_content`, item ids,
`phase`, `status` are dropped. Tools: functions as they are (`strict` kept); a `namespace` is flattened to
`<namespace>.<name>` (Muse's 33 tools become `muse.*`; KIT accepts dots), and a `function_call` carrying a `namespace`
goes back under the joined name; hosted tools (`web_search`) are dropped with a note. `tool_choice`,
`parallel_tool_calls` as they are (only with tools); `reasoning.effort` → `reasoning_effort` unchanged;
`max_output_tokens` → `max_tokens`; `temperature`, `top_p`; `text.format` → `response_format`. Dropped: `store`,
`include`, `prompt_cache_key`, `client_metadata`, `metadata`, `reasoning.summary`, `service_tier`, `truncation`,
`user`. `previous_response_id` is not supported (none of our harnesses uses it; `store: false` everywhere).

Back, streamed (Codex, Muse): `response.created`, `response.in_progress`, then per item in KIT's order
`output_item.added`, deltas (`reasoning_text.delta`, `content_part.added` + `output_text.delta`,
`function_call_arguments.delta`) as KIT streams them, the `.done` events and `output_item.done` with the complete
item, and `response.completed` with `usage` (`input_tokens`, `input_tokens_details.cached_tokens`, `output_tokens`,
`output_tokens_details.reasoning_tokens`, `total_tokens`). **Every event has `sequence_number`** (0, 1, 2, …; Muse
discards replies without it) and an `event:` line. Items: `reasoning` (`summary: []`, `content: [reasoning_text]`,
from KIT's `reasoning_content`), `message` (`output_text`), `function_call` (`arguments` exactly as KIT streamed
them, `call_id` = KIT's tool call id, `name` and `namespace` split again for namespaced tools, which is how Codex
routes them and one of the forms Muse accepts). Ids `resp_<32 hex>`, `rs_|msg_|fc_<hex>_<n>` (prefixed, which Codex
needs to send them back). KIT's `finish_reason: length` → `response.incomplete` with `max_output_tokens` (Codex then
retries, as with OpenAI); `content_filter` likewise. Not streamed (Trae, Muse's summarizer): one Response object
(`status`, `output`, `usage` with both details objects, which Trae reads). KIT is asked to stream either way, so a long
answer never waits on an idle connection.

### generateContent ↔ Chat Completions

To KIT: the model in the path, unchanged (Gemini CLI's side calls name Gemini models and fail at KIT, as shipped);
`systemInstruction` → `system`; `functionResponse` parts → one `tool` message each **whatever the content's role**
(Antigravity sends them as role `model`), `tool_call_id` = the response's id, `content` = `response.output` when that
is all, else the JSON of `response` (so `{"error": …}` stays visible); model text → assistant `content`,
`functionCall` → `tool_calls` with `arguments` = `args` as JSON in KIT's own spacing (`", "`, `": "`) and key order;
`thoughtSignature` and thought parts the harness keeps (none do) are dropped or sent as `reasoning_content`; user text
parts → a string or a list; `inlineData` images → data URLs. `functionDeclarations` → function tools
(`parametersJsonSchema` as is, `$schema` included; OpenAPI `parameters` lower-cased); `toolConfig` → `tool_choice`;
`thinkingLevel` → `reasoning_effort` (`HIGH` → `high`; Antigravity's no-effort `thinkingBudget: -1` → none);
`maxOutputTokens` → `max_tokens`; `temperature`, `topP`, `stopSequences`, penalties, `seed`; JSON
`responseMimeType` → `response_format`; `topK` dropped with a note.

Back, `?alt=sse`: one `data:` event per KIT delta (`\r\n\r\n` between events, as Google's server): reasoning as
`{"text": …, "thought": true}` **only with `includeThoughts`**, text as `{"text": …}`; the calls complete (`args` an
object in the model's key order, `id` = KIT's tool call id, so neither client invents one) in the last event, which
also has `finishReason` (`stop`/`tool_calls` → `STOP`, `length` → `MAX_TOKENS`, `content_filter` → `SAFETY`) and
`usageMetadata` (`promptTokenCount`, `candidatesTokenCount` = completion − reasoning, `totalTokenCount`,
`thoughtsTokenCount`, `cachedContentTokenCount`), plus `modelVersion` and `responseId` on every event. **Arguments KIT
streams that don't parse as a JSON object:** the call is dropped and `finishReason` is `MALFORMED_FUNCTION_CALL`, what
Gemini itself answers for a bad call (Gemini CLI retries it; Antigravity's handling of it was not provoked in research:
see "For the user"). `:generateContent`: one GenerateContentResponse; `streamGenerateContent` without `alt=sse`: a JSON
array.

### Errors

KIT's status passes through; the body is rewritten into the client's API shape (KIT's own is in
`upstream_resp_text`): Responses `{"error": {"message", "type", "param", "code"}}`, with `code:
"context_length_exceeded"` when a 400's message reads like a context overflow (as OpenAI's API answers it; Codex
0.162.1 reads that code only from a streamed `response.failed`, so an HTTP 400 ends its turn whatever the code and it
does not compact: corrected 2026-11-26 by the Codex entry; Muse ends the run, as shipped; **KIT's exact overflow wording is not verified**, the match is a pattern); Gemini
`{"error": {"code", "message", "status"}}` (`INVALID_ARGUMENT`, `NOT_FOUND`, …). **One exception, Gemini CLI:** it
gives up on a request whose response headers take over 60 s, and KIT took 39 s before its headers in a live check
(2026-11-26). So for a streamed Gemini call from the TypeScript SDK (`gl-node` in `x-goog-api-client`) the proxy
answers 200 at once, and a KIT error then comes the way Google reports an error mid-stream: one bare JSON
`{"error": {"code": <KIT's status>, …}}` (no `data:`), which the SDK raises as `ApiError` with that status, as it
would for an HTTP error (checked with `@google/genai` 1.30.0: 429 and 400 raised with their status; Gemini CLI retries
429/5xx). The entry then has `status: 200` and `upstream_status` = KIT's. Antigravity's Go client has no such limit and
gets KIT's status directly. An error object inside KIT's stream becomes `response.failed` / that Gemini error. A stream KIT cuts before its finish reason is cut for the client
too (no completion event; Codex and Gemini CLI retry, as against their own APIs). A body the proxy can't parse gets
400 from the proxy and never reaches KIT.

### Calls whose answer never arrives

A client that hangs up while its answer is still awaited (Grok Build exits with its turn summary open in 62% of board
trials) is noticed within 0.5 s: the upstream call is closed (KIT stops generating) and the entry is written at once,
`client_disconnected: true`, `status: null` if nothing had come back. A client that hangs up after the last event
(`[DONE]`, `response.completed`) is not counted as a disconnect. On SIGTERM/SIGINT the proxy stops accepting, then
writes every open call as it stands (`proxy_shutdown: true`, `error`), so a restart loses no request.

### Checks (2026-11-26)

- `proxy/test_recorder.py`: 34 tests (stdlib unittest, `python3 -I proxy/test_recorder.py`, ~4 s): every captured
  request in `research/{codex,muse-code,trae-agent,gemini-cli,antigravity-cli}-versions/` translated; writers checked
  against Codex's parser rules and Muse's `sequence_number` rule; round trips (what the proxy sends comes back as the
  same assistant message); a stub upstream for routes, keys, the root log, `HEAD`, `?beta=true`, embeddings, errors
  (incl. Gemini's early-headers error), a chunked request body, a client hanging up, SIGTERM.
- A test instance on `127.0.0.1:18788` against a stub upstream: each folder's captured first request; Trae's own
  `OpenAIClient.chat` (OpenAI SDK 1.86.0 from Trae's lock), the OpenAI SDK's `responses.stream` accumulator,
  `@google/genai` 1.30.0 (the SDK Gemini CLI bundles), streamed and not. No key in any recording.
- Live, the same test instance against KIT (`kit.glm-5.3-flash`), each captured first request sent once:

| Harness (captured first request) | Answer | Parser check |
|---|---|---|
| Codex 0.162.1 (board settings) | 1,609 events, reasoning + `exec_command`, `response.completed`, 2,584 in / 4,601 out tokens, 93 s (KIT sent its headers after 39 s) | Codex's rules; OpenAI SDK accumulator: completed, the call intact |
| Muse Code 1.4.25 (160 KB) | 9 events, `muse.write_file` → `name: write_file`, `namespace: muse`; 34,090 input tokens | Muse's rules (`sequence_number`, items, usage); OpenAI SDK accumulator |
| Trae Agent e839e55 (not streamed) | one Response: reasoning + `bash` call, usage with both details | Trae's own `OpenAIClient.chat` on that answer: the call parsed, history item with `id` and `status` |
| Gemini CLI 0.71.1 | 2,531 events (21,970 chars of thought parts), one complete `write_file` call, `STOP`, usage incl. `thoughtsTokenCount` | Gemini CLI's reader rules; `@google/genai` 1.30.0 on that answer: the call with its id and args |
| Antigravity CLI 1.5.18 | one event: `write_file` (`Content`, `Path`), `STOP`, usage | agy's rules (research §5; its Go SDK can't run offline) |
| `@google/genai` streamed (sends `gl-node`: early headers) and not streamed | a complete call; text + one thought part | the SDK itself |
| `POST /v1/messages?beta=true` (Anthropic shape) | 200, thinking + text: the query string reaches KIT | — |
| `POST /v1/embeddings`, `text-embedding-3-small` | **500 `Internal Server Error`** (text/plain): KIT doesn't serve it | — |
| `HEAD /r/<id>` | 404 from the proxy with the key; 401 without (the keyless rule) | — |

### Choices for the user (made conservatively by the build, 2026-11-26)

1. **Reasoning the harness sends back reaches KIT** as `reasoning_content` (Codex and Muse re-send it; Trae, Gemini CLI
   and Antigravity drop it themselves). Alternative: drop it in the proxy (KIT then sees less than the harness meant).
2. **Gemini: arguments that don't parse** → the call is dropped and `finishReason: MALFORMED_FUNCTION_CALL` (Gemini's
   own answer; Gemini CLI retries). Antigravity's handling of that reason was never provoked. Alternative: pass the
   call with `args: {}`.
3. **Gemini CLI gets 200 at once** (KIT's errors as an in-stream error the SDK raises with KIT's status), because of
   its 60 s header limit. Alternative: KIT's status directly, with the risk of aborted and repeated requests under load.
4. **KIT's `finish_reason: length` → `response.incomplete`** for Responses clients, as OpenAI does: Codex retries the
   whole request (up to 5 times). Codex sends no output limit, so KIT's default applies.
5. **`HEAD /r/<id>` (Claude Code's warm-up) is answered 404 by the proxy**, like every probe outside `/v1`, not
   forwarded to KIT (no KIT path corresponds to the base URL's root). `HEAD` under `/v1/` is forwarded.
6. **`POST …/responses/input_tokens` forwarded as is** (KIT 404/405), as shipped; MiniMax goes on without it.
7. **Embeddings:** KIT answers 500 for `text-embedding-3-small`; OpenClaw's memory search falls back as against any
   failing embedder (its retry behaviour on a 500, rather than the board's refusal, is unchecked).
8. **The overflow code** (`context_length_exceeded`) is set from a pattern on KIT's 400 message; KIT's real wording
   for an over-long prompt has not been seen yet.

## Since 2026-12-09: a second instance for OpenRouter

For the specialized harnesses (recorded through OpenRouter), a second instance
forwards to OpenRouter instead of KIT, on port 8789, recording into `recordings/openrouter/` so KIT's daily request
count (which globs `recordings/*.jsonl`) stays KIT's. Harnesses name OpenRouter's model id (`z-ai/glm-5.3-flash`,
the same model as KIT's `kit.glm-5.3-flash`; OpenRouter picks the provider). Manifests refer to such recordings as
`openrouter/<id>`. Key: `$MOUSEION_SECRETS/openrouter-key.txt`, as an env file `$MOUSEION_SECRETS/openrouter.env` (never print
either). Start from `mouseion/`:

```bash
systemd-run --user --unit=mouseion-recorder-or --working-directory="$PWD" \
  -p StandardOutput=append:$PWD/recordings/openrouter/recorder.out -p StandardError=append:$PWD/recordings/openrouter/recorder.out \
  /usr/bin/python3 -I proxy/recorder.py --listen 127.0.0.1:8789 --listen 192.0.2.1:8789 \
  --upstream https://openrouter.ai/api/v1 --upstream-key-env OPENROUTER_API_KEY \
  --env-file $MOUSEION_SECRETS/openrouter.env --key-file $MOUSEION_SECRETS/mouseion-proxy-key.txt --out recordings/openrouter
```
