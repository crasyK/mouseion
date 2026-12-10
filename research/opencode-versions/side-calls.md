# OpenCode 2.2.7: side calls

Every request OpenCode's server sends besides the main model requests, in a run as Harbor starts it. §1 (the title) was
captured by running OpenCode's own request path offline (`README.md`); §2–§4 come from source (a research agent of
this session; `side-calls-other.md` merged here). Paths under `packages/`.

## 1. The session title

**When.** At turn start, not after the turn: `SessionRunnerLLM.drain` promotes the user's input and, if the session is
a root session and still untitled, forks `SessionTitle.generate` into a `FiberMap` (`core/src/session/runner/llm.ts:
198-204`, "Title generation starts once input is visible and must not delay model execution"). It runs concurrently
with the first main request, so the two go out within milliseconds in either order (the driver saw the main request
first; the board's 2.2.6 trial saw the title 0.09 s first). Once per run (the session is titled afterwards). `opencode
run` doesn't wait for it: in a run shorter than the title's answer, the CLI exits on idle and the server's shutdown
cuts the title stream (§4).

**Which model** (`core/src/session/context.ts:99-134`, `core/src/model.ts:306-318`):
1. the `title` agent's own model, if configured (not under Harbor);
2. else the catalog's **small model of the session's provider**: the first `active`, text-in/text-out model of family
   `gpt-luna`, then `gemini-flash-lite`, `gemini-flash`, `claude-haiku`, at its first variant among `none`, `minimal`,
   `low`. Under Harbor's provider id `openai` this is OpenAI's catalog: **`gpt-6-luna` at `none`** with the bundled
   snapshot (the live catalog, fetched at start, may name a newer one);
3. else the session's model at a lower variant (`low` below a selected `high`): e.g. `kit.glm-5.3-flash` at `low`
   under a provider id the catalog doesn't know (driver, provider `kit`);
4. if the attempt fails (any `AI.Error`: HTTP error, broken stream), **once more with the session's model as selected**
   (`kit.glm-5.3-flash`, `reasoning_effort: "high"`), immediately (`core/src/session/title.ts:144-147`).

Under Harbor the first attempt asks KIT for `gpt-6-luna`, which KIT doesn't serve (an HTTP error expected), so a
recording should hold two title requests: `gpt-6-luna`/`none` (failed), then `kit.glm-5.3-flash`/`high`. Driver
scenario `s5-quirks` (a 400 for the first) reproduces exactly that.

**Request** (`core/src/session/title.ts`, `core/src/session/model-request.ts` kind `title`): Chat Completions to the
same base URL, compact JSON, keys `model, messages, stream, stream_options, store, reasoning_effort` (no `tools`, no
output limit: "Titles and generate keep the provider default"). Messages:
- `system`: the `title` agent's prompt (`core/src/plugin/agent.ts`), 2,029 characters, verbatim in
  `harnesses/opencode/2.2.7/title.yaml`;
- `user`: `Here is the first message of the conversation:\n\n<message>\n<the task as typed>\n</message>\n\nReply with only
  the title.` (`messagePrompt`; the conversation form applies only to an already-titled session).

Example: `example-request-2.2.7.json` → `title_request` (2,237 bytes for a 92-character task). The reply is streamed;
the title is its first non-empty line, trimmed, cut to 100 characters (`...` past 97); it renames the session and never
enters the conversation. Its usage is recorded as `source: "title"`.

**2.2.6** sends the same request; 2.2.7 only filters Responses-API commentary out of the reply.

## 2–4. Other requests

Source: tag `v2.2.7` (`fedc6f20`); paths under `packages/core/src/` unless they start
with `packages/`. Read only; nothing was run.

**Processes.** `opencode run --standalone` (the CLI) spawns `opencode serve --stdio --port 0` with a random
`OPENCODE_PASSWORD`, stdin as an ownership lease, stderr ignored, SIGTERM then SIGKILL after 3 s
(`packages/cli/src/services/standalone.ts:17-32`). The CLI only talks to that child over `127.0.0.1` (basic auth, event
stream); every outbound request below comes from the **server** unless noted. The server lives until its stdin closes
(`packages/cli/src/server-process.ts:212-213`, `:233-245`), i.e. until the CLI exits after the session goes idle and the
prompt's background jobs are done (`packages/cli/src/run/noninteractive.ts:238-253`).

**Harbor's config** (one provider with `package`, `settings.baseURL/apiKey`, `models: {<model>: {}}`) sets none of
`warming`, `compaction`, `experimental`, `plugins`, `mcp`, `instructions`, `skills`, `formatter`; release builds run on
channel `latest`, so every feature flag is off (`flag.ts:35`).

### 2. Requests that reach the model base URL (the recording proxy)

| Request | Trigger | Default under Harbor | Body | Switch |
|---|---|---|---|---|
| Compaction summary (auto) | before a step when the estimate ≥ ceiling (`runner/llm.ts:248-254`) | **on** | usually the unchanged thread + user summary prompt, streamed (`compaction.md`) | `compaction.auto: false` |
| … nudge retry | summary reply lacks every template heading (`session/compaction.ts:505-512`) | on | same + second user message (nudge), failed reply dropped | — |
| … shrink retries | summary rejected as too long (`:683-692`) | on | text transcript, `tools: []`, at 85/70/50/35% | — |
| Compaction summary (overflow) | primary request rejected as context overflow before any output, once per step (`step.ts:166-177`, `runner/llm.ts:312-318`) | **on** | text transcript at 85% of the rejected size | `compaction.auto: false` |
| Background summary (`precompute`) | before each request and **after the final reply** when within 60k of the ceiling (`runner/llm.ts:255`, `:322-329`) | **off** (flag `background_compaction`) | thread up to the latest response + summary prompt | `OPENCODE_FLAGS=background_compaction`, `experimental.background_compaction`, `experimental.all_flags` turn it on |
| Native compaction (`llm.compact`) | models whose `compaction.type` is `native` (`:314`, `:565-603`) | n/a: OpenAI-compatible Chat cannot compact natively | — | — |
| Cache-warming ping | after each primary/compaction/generate request, at idle: every `interval` ("auto" = 90% of the model's `cache.ttl`, else 4 min) for `duration` 30 min after the last request (`plugin/warming.ts:14-18`, `:35-37`, `:94-131`) | **off**: needs top-level `warming` or the provider/model `cache.warming` (`:44-53`) | `ctx.session.generate`: full session history, tools, + user `This is a keep-alive request. Do not perform any work or use tools. Reply with exactly: OK` (`:15`, `session/generate.ts:56-73`); stops after a ping whose cache write > read | leave `warming` unset; `"plugins": ["-opencode.warming"]` |
| Goal judge | session about to go idle with an active `/goal` (`runner/llm.ts:178-189`, `plugin/goal.ts:104-136`) | off unless the prompt is `/goal …` | `ctx.session.generate`: history + judge prompt | — |
| Local-provider discovery | plugin start, then every 30 s, and on `config.updated` (`plugin/provider/local.ts:38`, `:129`, `:145-147`) | **only if the provider ID is `vllm`, `ollama` or `lmstudio`**: then `settings.baseURL` (with `/v1` or `/api` stripped) is probed | vLLM `GET <root>/health` + `GET <root>/v1/models` (`vllm.ts:18-23`); Ollama `GET <root>/api/tags` + `POST <root>/api/show` per model (`ollama.ts:48-70`); LM Studio `GET <root>/api/v1/models` (`lmstudio.ts:27-32`); `Authorization: Bearer <apiKey>` when set; 1 s timeout (`local.ts:163-170`) | use another provider ID, or `"plugins": ["-opencode.provider.vllm", "-opencode.provider.ollama", "-opencode.provider.lmstudio"]` (remove ops, `config/plugin/source.ts:116-123`, `plugin/supervisor.ts:34-40`) |

No GET `/models` probe exists for a generic OpenAI-compatible provider; only the three local plugins above (and
authenticated Copilot/Modal/ChatGPT/DigitalOcean/Azure plugins, which need their own credentials) list models.

### 3. Requests to other hosts (never the proxy)

| Host / path | Trigger | Default under Harbor | Switch |
|---|---|---|---|
| `https://models.opencode.ai/experimental/v2.0/api.json?type=…` (models.dev catalog; v1 `/api.json` fallback only for custom mirrors) | server start (background), then every 5 min with `If-None-Match`; `User-Agent: opencode/latest/2.2.7/<client>`; 10 s timeout, 2 retries (`models-dev.ts:494-497`, `:538-551`, `:571-584`, `:659-695`) | **on**. A fresh container boots on the bundled snapshot (`:604-606`, `:638-646`); the first successful fetch always writes the cache, invalidates and publishes `Refreshed`, and the models.dev plugin reloads providers (`plugin/models-dev.ts:70-78`). **Model limits (ceiling, `max_tokens`) can switch from bundled to live values early in the run.** | `OPENCODE_DISABLE_MODELS_FETCH=1` (bundled snapshot only), `OPENCODE_MODELS_PATH=<file>` (pin), `OPENCODE_MODELS_URL` (mirror) (`packages/cli/src/server-process.ts:117-121`) |
| `http://127.0.0.1:8000/health`, `…:11434/api/tags`, `…:1234/api/v1/models` | same 30 s discovery loop, default origins (`local.ts:46-52`) | **on** when the provider ID is not that plugin's; connection refused inside a Terminal-Bench container unless something listens there | the `plugins` remove ops above |
| `https://github.com/BurntSushi/ripgrep/releases/download/<v>/…` | first ripgrep use (grep/glob tools) when `rg` is neither on `PATH` nor in `$XDG_CACHE_HOME/opencode/bin` (`ripgrep/binary.ts:118-137`) | on, lazily | install `rg` in the image |
| npm registry (`https://registry.npmjs.org` or `.npmrc` `registry`, `packages/util/src/npm-config.ts:35-39`) | package plugins from config `plugins` (install + update check at activation and every 24 h, `plugin/update.ts:9`, `plugin/supervisor.ts:176-188`, `:207`); built-in formatters `prettier`/`oxfmt`/`biome` install their own copy (`formatter/builtins.ts:79-86`, `:135-137`, `packages/util/src/npm.ts:447-456`) | **off**: no `plugins`; formatters are registered only when config sets `formatter` (`config/plugin/formatter.ts:29-31`) | — |
| `https://mcp.exa.ai/mcp` (keyless Exa), other search providers | the model calls `websearch` (`plugin/websearch/exa.ts:9`, `:28-40`) | on if the model uses the tool | websearch provider config / policy |
| any URL | the model calls `webfetch` (or Code Mode `fetch`) | model-triggered | permissions |
| `https://opencode.ai` Console (`/api/v2/config`, instructions, skills, usage limits; minute poll), Console watches | only with a signed-in `opencode` connection (`plugin/provider/opencode.ts:223-227`, `:566-575`); watches also need flag `console_watches` | **off** (fresh container, no credentials) | — |
| `<origin>/.well-known/opencode` and its remote config | only origins added with `opencode auth login <url>`, kept in KV (`wellknown.ts:107-151`) | **off** | — |
| config `instructions` / `skills` URLs | config load (`config/plugin/instruction.ts:151-177`, `skill/discovery.ts:90-103`) | off (none configured) | — |
| MCP servers | config `mcp` | off (none configured; `plugin/mcp-codemode-defaults.ts` only edits configured ones) | — |
| OTLP `<endpoint>/v1/logs`, `/v1/traces` | CLI and server processes, when `OTEL_EXPORTER_OTLP_ENDPOINT` is set (`packages/cli/src/index.ts:150-158`, `packages/util/src/observability/otlp.ts:64`, `:75`) | **off** | leave the env unset |
| `https://opencode.ai/update/api/<channel>/<artifact>/<distribution>?current=…` (or Homebrew API) | TUI (`default` command) and `opencode upgrade` only (`packages/cli/src/commands/handlers/default.ts:62-140`, `services/updater.ts:281-284`) | **never in `opencode run`** | `OPENCODE_DISABLE_AUTOUPDATE=1` |

No other telemetry or analytics client exists in `core`, `cli`, `server`, `util` or `ai` (searched for OTLP, Sentry,
Segment, PostHog, "analytics", "telemetry").

### 4. What can fire after the last reply or at idle

| What | Default | Reaches proxy? |
|---|---|---|
| Background summary started from `Completed` (`runner/llm.ts:322-329`); nothing waits for it, so it races the CLI exit and the server's shutdown (request cut mid-stream) | off | yes |
| Cache-warming pings while the server is still alive (4 min / 90% TTL cadence) | off | yes |
| Goal judge in `experimental.idle`, before idle | off | yes |
| Title generation still streaming if the run was very short (fiber started at prompt admission, `runner/llm.ts:201-204`) | on (main agent's section) | yes |
| models.dev 5-min poll | on | no |
| Local discovery 30-s loop | on | only with provider ID `vllm`/`ollama`/`lmstudio` |

With Harbor's config and a release binary, **only the title can outlive the last reply on the proxy side**; the
compaction requests all happen before a step, inside the run.

### 5. 2.2.6 → 2.2.7

Warming was rewritten (2.2.6: default interval 4 min, "auto" skipped models without `cache.ttl`, ping on a fixed loop;
2.2.7: "auto" default = 90% of `cache.ttl` or 4 min, compaction requests count as running, the loop stops after a cache
miss) but is still off by default (`plugin/warming.ts` diff). New flags `codemode_vm`, `console_watches` (off). New
`opencode-watches.ts` (Console-only). `session/generate.ts` now records usage for generate calls. No change to models.dev
fetching, local discovery, ripgrep, npm, OTLP or the updater.

### Not verified

- Nothing was executed; "default on/off" is from reading defaults and conditions, not from captured traffic.
- That release binaries are channel `latest` (flags off) and that `photonWasm` is non-empty in them (otherwise the
  default local-discovery origins are dropped, `local.ts:46-52`).
- Whether the models.dev refresh lands before or after the first model request on a cold container, and whether the
  bundled snapshot in the 2.2.7 binary differs from the live catalog for the models in question.
- That Harbor's provider ID is not `vllm`/`ollama`/`lmstudio`/`openai` (with `openai`, `max_tokens` is also dropped from
  primary and compaction requests, `plugin/provider/openai.ts:325-330`).
- Whether `ctx.session.generate` (warming, goal) streams or not on the OpenAI-compatible route.
- Exact grep/glob paths that first touch ripgrep.
