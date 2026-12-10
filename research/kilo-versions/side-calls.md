# Kilo CLI 7.8.32: every request besides the main loop

From the offline captures (every outbound request of `kilo run` is in the recordings; `arrivals.txt` has the times)
and source. One process: `kilo run` serves its own session in-process (no `serve` child, unlike OpenCode 2.2.7's
`--standalone`), so everything below leaves from the same PID.

## Overview (scenario `Fks1`, 4 main requests)

| # | When | Request | To | Through our proxy? |
|---|---|---|---|---|
| 1 | start | `GET https://models.dev/api.json` (UA `opencode/latest/7.8.32/cli`) | models.dev | no |
| 2 | start | `POST https://us.i.posthog.com/batch/` (`CLI Start`) | PostHog | no |
| 3–4 | start | `GET https://ai-gateway.kilo.ai/api/v1/models` (UA `opencode-kilo-provider/7.8.32`), twice | Kilo gateway | no |
| 5 | start | `POST …/batch/` again (the first got the driver's 404) | PostHog | no |
| … | main loop | `POST <base>/chat/completions` × 4 | the model | **yes** |
| — | first `glob`/`grep` without `rg` on PATH | `GET https://github.com/BurntSushi/ripgrep/releases/download/15.1.0/ripgrep-15.1.0-x86_64-unknown-linux-musl.tar.gz` | GitHub | no |
| n-1 | turn end | `GET …/api/v1/models` | Kilo gateway | no |
| n | **after the last reply** | `POST <base>/chat/completions`: the **title** | the model | **yes** |

Only the main requests and the title go through the proxy. The rest are part of the trial's network traffic, not of
the model wire (a rebuild ignores them); `harbor.md` lists the switches.

## 1. The title (Kilo's change: deferred to the end of the turn)

- **When:** `KiloSessionTitle.deferred` (`kilocode/session/title.ts`) runs at normal turn end, i.e. **after the last
  model reply**, and forks the request into the service scope. It runs only while the session has the default title
  and only when the conversation is "nameable": two real user messages, or a completed tool call in this turn, or a
  first message of at least 200 characters (every Terminal-Bench task qualifies). At most 4 attempts per session.
  OpenCode 1.18.26 and 2.2.7 send the title at the **start** of the turn, concurrent with the first main request.
- **Exit race (measured, `Fks5-slowtitle`):** with the title's reply delayed 8 s, the title went out 0.04 s after the
  last main reply and `kilo run` exited 1.5 s later without waiting; the request was abandoned. With an instant reply
  (`Fks1`) it completed before the exit. Against KIT (seconds per reply) the title will nearly always be cut: the proxy
  sees the request and a client that hangs up. A wrapper wait can't help: the process ends by itself.
- **Model:** the `title` agent's model if configured, else `Provider.getSmallModel(provider)` (none for provider `kit`;
  for `openai` also the session model in the capture), else the session model: `kit.glm-5.3-flash`.
- **Request** (`example-request-7.8.32.json` → `title_request`): `small: true` →
  `{"model","max_tokens":32000,"reasoning_effort":"none","messages","stream","stream_options"}` (`reasoning_effort:
  "none"` because the model is marked `reasoning: true`, `ProviderTransform.smallOptions`; absent without it); no
  tools, no `tool_choice`; `retries: 2` (AI SDK `maxRetries`).
  - system: `agent/prompt/title.txt` (2,096 chars, `You are a title generator. You output ONLY a thread
    title. …`, OpenCode 1.x's text unchanged), no soul (`shouldIncludePersona`), no environment.
  - user (Kilo's text, a plain string): `Generate a title for this conversation:\n\nTitle the task, not the reference.
    …\n\nUser messages, oldest to newest:\n1. <task, ≤1,000 chars>` + when tools ran in this turn
    `\n\nWork done so far:\n- <tool>: <its title>\n<output, ≤500 chars>` (at most 2 excerpts). OpenCode 1.x sends the
    conversation's messages after `Generate a title for this conversation:\n`.
- **Result:** the first non-empty line, `<think>` blocks removed, cut to 100 characters; stored as the session title.
  Nothing else is sent.

## 2. Telemetry (Kilo only)

`@kilocode/kilo-telemetry` (PostHog, `posthog-node` 4.4.0): `CLI Start` at launch with app name/version, platform, OS
version and architecture, a `distinct_id` (a machine id kept in `$XDG_DATA_HOME/kilo/telemetry-id`). More events
(sessions, tool use) are defined in `packages/kilo-telemetry/src/events.ts`; only `CLI Start` appeared in these short
runs. Off with `KILO_TELEMETRY_LEVEL=off` or config `experimental.openTelemetry: false`
(`kilocode/cli/setup.ts:99`, `Telemetry.level`). The payload carries Kilo's public project key (not ours; not copied
here).

## 3. Catalogs

- **models.dev** (`packages/core/src/models-dev.ts`): the release reads its embedded snapshot, then refreshes from
  `https://models.dev/api.json` in the background (5-minute TTL cache in `$XDG_CACHE_HOME/kilo/models.json`). With
  provider `kit` the catalog changes no request. Off: `KILO_DISABLE_MODELS_FETCH=1`.
- **Kilo gateway models** (`packages/kilo-gateway`): `GET https://ai-gateway.kilo.ai/api/v1/models`, no
  credentials, for the `kilo` provider's model list (three times per run here). No switch found short of the
  `kilo` provider being disabled (`disabled_providers: ["kilo"]` in config; not tested).

## 4. Downloads

ripgrep 15.1.0 from GitHub on the first `glob`/`grep` if `rg` isn't on PATH (`packages/core/src/ripgrep.ts`); a
Terminal-Bench image usually lacks it. A failed download is the tool's error result (`tool-results.md`).

## 5. What is not sent

- No session summary request: `summary.summarize` at step 1 computes file diffs locally.
- No memory capture or digest (Kilo Memory is off by default, `memory.md`).
- No share, cloud-session sync, indexing or auto-update request in `kilo run` without a Kilo login (none seen; all
  are gated on auth or config).
- No compaction with the wrapper's config (`compaction.md`).

## For a rebuild

The title is a `stop` hook launching a title harness (§13.1, the Hermes pattern), with the host supplying
`max_tokens`/`reasoning_effort` and the excerpt text. The replay must accept that the recording may show the title
request without a usable answer (client gone) or not at all, and must not count a missing title as a difference.
