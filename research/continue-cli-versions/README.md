# Continue CLI (`cn`): the model-facing layer (round 8, part 2)

Research for a Mouseion entry (brief `docs/briefs/new-entry.md`, phase 1 only), done 2026-11-26 from source and from
the CLI's own code run offline. Scope: what `cn` sends to the model endpoint in a headless single-task run
(`cn -p --auto --config <file> "<task>"`, an OpenAI-compatible Chat Completions endpoint, Terminal-Bench). There is
**no Harbor adapter**: `harbor.md` designs our own wrapper. Nothing was committed; no model was called; no sign-in
was attempted; every scripted tool call was mine (file reads, `echo`, `seq`, an edit of a scratch file, an `exit 3`).

## Starts without a Continue account: yes

With a local config file (`--config <path>`, or `~/.continue/config.yaml`) `cn -p` loads the models from that file
and never contacts Continue's hub: no login, no assistant list, no remote config (`configLoader.determineConfigSource`:
`--config` first, then `~/.continue/config.yaml`; only when neither exists does it fetch the hub's
`continuedev/default-cli-config`, which needs the network). Onboarding is skipped when `--config` is given
(`onboarding.runOnboardingFlow`). 1.5.46 removed the last "Login Required" path (commit `a80b6a4`, "remove dead login
requirement"). `${{ secrets.NAME }}` in the config resolves from the environment first (`CLIPlatformClient`), so the
key need not be written into the file. Checked in the jail: every scenario ran to its end with only the stub port
connected. **Not a Round X candidate.**

The one call to Continue's servers is not optional: at module load `version.ts` runs
`fetch("https://api.continue.dev/cn/info?id=<machine id>")` (the SHA-256 machine id from `node-machine-id`) to learn the
latest version. Its failure is logged and ignored; headless mode never auto-updates (`UpdateService` skips the check in
headless). No setting turns the fetch off (`side-calls.md`).

## Version: 1.5.47 (not on the Harness Leaderboard; latest on 2026-11-26)

| What | Value |
|---|---|
| npm | `@continuedev/cli@1.5.47`, published 2026-06-18 21:40 UTC (dist-tag `latest`; `beta` is the older `1.5.43-beta.20260203`) |
| Tarball | `cli-1.5.47.tgz`, sha256 `bcf43fd5db041dbff4ee2eb9639a8cc732eba5d7f5ea137c0ef2025976fa3724`, integrity `sha512-gtpewV3RoIOD9dyTtKIBi1SY0VOHRu3Ehe7C/mmnswm+j34MPyrcQhQaWj/m+jdfGO4fNIKdrgGIlLso1ULDFw==`, shasum `78fd1f0c1274a9b52b10e7a1a68fa5d20e6453fb`, npm provenance (SLSA v1) attached |
| Source | monorepo https://github.com/continuedev/continue, `gitHead` **`d3f60ba9dd3fb5bfd3c91d6fbb41ce1aa768db45`** (2026-06-18 14:36 −0700, "fix(cli): use explicit model definitions in default config instead of Hub slugs (#12804)"), tree `b934853229d9f5b1b19bec406ccbfbebcee6caec`. No `v1.5.47` git tag (tags stop at `v1.5.45`). The package's `src/` equals `extensions/cli/src` at that commit; that commit is still the newest one touching `extensions/cli` on 2026-11-26 (dormant since June) |
| Bundle | `dist/index.js` (13 MB, esbuild, minified), sha256 `500cf1ae9637ba397fcb5ae0856fdd31b9ad49ba45a32e277477452be196e5d6`; it bundles the monorepo's `core/`, `packages/openai-adapters`, `packages/config-yaml`, `packages/fetch` at that commit, the **`openai` npm SDK 5.23.2**, `gpt-tokenizer`, ink/React |
| Runtime deps | only four unbundled: `fdir ^6.4.2`, `find-up ^8.0.0`, `fzf ^0.5.2`, `js-yaml ^4.1.1` (+ optional `sharp`). Resolved 2026-11-26: fdir 6.5.0, find-up 8.0.0 (locate-path 8.0.0, p-locate 6.0.0, p-limit 4.0.0, yocto-queue 1.2.2, unicorn-magic 0.3.0), fzf 0.5.2, js-yaml 4.3.2 (argparse 2.0.1), @img/sharp-linux-x64 0.33.5. None of them reaches the request bytes |
| Node | not declared (`engines` absent); captured on Node 22.23.1, which appears on the wire (`x-stainless-runtime-version: v22.23.1`) |

The bytes come from the **minified bundle**: the OpenAI SDK's user agent is `<constructor name>/JS 5.23.2` and the
minifier renamed the class to `ls`, so every request says **`user-agent: ls/JS 5.23.2`**; some error texts carry
minified names too (`t.startsWith is not a function`). Pin the tarball by hash, not just the version.

## License

Apache-2.0 (`LICENSE` in the monorepo, `"license": "Apache-2.0"` in package.json; no NOTICE file). Quoting prompts and
tool texts needs the licence kept and changes marked.

## Files

| File | What |
|---|---|
| `harbor.md` | no Harbor adapter: what our wrapper must do (install, config, command, environment), applying decisions 10–12 |
| `prompt-assembly.md`, `system-prompt-1.5.47.txt`, `system-prompt-1.5.47-git-agents-md.txt` | the 1.4 KB system prompt (cwd, git, platform, UTC date, git status, commit signature, headless note, AGENTS.md/rules); the task verbatim |
| `tools-1.5.47.json` | the 11 tools as sent with `--auto` (9 without) |
| `request-assembly.md`, `example-request-1.5.47.json` | the body (`model, messages, stream, tools, stream_options` + `reasoning_effort` from the config), headers, history without reasoning, argument text = `model_order`, `"{}"` for unparseable |
| `tool-results.md` | result texts, Bash's tail truncation divided by the number of parallel calls, error wordings, read-before-edit |
| `side-calls.md` | `/cn/info` at start-up; retries (SDK + CLI backoff); no title; compaction requests |
| `compaction.md`, `compaction-request-1.5.47.json`, `compacted-request-1.5.47.json` | summary request in the same conversation (tools included), the task dropped afterwards, a `continue` user message |
| `memory.md` | sessions under `~/.continue/sessions`, AGENTS.md/CLAUDE.md/CODEX.md, rules, skills; nothing across trials |
| `drivers/` | the jail, the stub, the run script, the scenarios, the Node DNS/fetch logger |

## Drivers (offline, the real program)

`drivers/cn_run.sh <label> <scenario.json> <port> [task]` runs the npm-installed `cn` (`npm install --ignore-scripts`
of the pinned tarball into the scratchpad) as `cn -p --auto --config <cfg> "<task>"` with `HOME` and the working
directory in the scratchpad, `env -i`, under **`drivers/netjail2`** (loopback only to the stub's port, port 53 refused
at `connect()` so DNS can't leave by `write()`/`writev()` either, DNS sends parsed and refused, resolver Unix sockets
refused, `io_uring` off; self-test `jailtest.py`/`jailtest.js`, including Node's `dns.lookup`, c-ares and `fetch`).
The model is `drivers/scripted_stub.py`. `drivers/dnslog.cjs` (preloaded with `NODE_OPTIONS=--require` for some runs)
logged every DNS lookup and every `http.request`/`fetch` URL with its call site: only
`https://api.continue.dev/cn/info?id=…` (refused) besides the stub. Config files: the default in `cn_run.sh` (literal
dummy key), `cncfg-wrapper.yaml` (the wrapper's: key from `${{ secrets.MOUSEION_PROXY_KEY }}`,
`requestOptions.extraBodyProperties.reasoning_effort: high`), `cncfg-compact.yaml` (`contextLength: 20000`).

Scenarios: `text` (one answer; also `noauto` without `--auto`, `multiline` with a multi-line task), `cntools` (5
requests: parallel calls, List, Read, Bash, Checklist, Edit, an unknown tool, unparseable arguments, a missing file, a
40,000-line output, a failing command; also run as `wrapper` with the wrapper's config), `cnshapes` (argument texts:
reordered keys, `30.0`, `1e2`, a 20-digit integer, a duplicate key, an array, non-JSON, empty, a wrong type, the
`{"arguments":…}` envelope), `cnerrors` (500, 429, 400), `cnempty` (a reasoning-only reply), `cnask` (AskQuestion),
`cnexit` (Exit), `cncompact` (window 20,000), `agentsmd` (git repository with an untracked file and an AGENTS.md).

## Findings in one paragraph

`cn` sends one **streamed** `POST {apiBase}/chat/completions` per model call through the bundled OpenAI SDK 5.23.2:
compact JSON, keys `model, messages, stream, tools, stream_options {"include_usage":true}`, plus whatever
`requestOptions.extraBodyProperties` adds at the end (our `reasoning_effort: "high"`); **no `max_tokens`, no
temperature, no `tool_choice`**. Headers start `accept, accept-encoding: gzip, deflate, br, authorization, …,
user-agent: ls/JS 5.23.2`, the `x-stainless-*` set (Node version included), then `Host`, `Connection`. One system
message: a 1.4 KB prompt with the working directory, `Is directory a git repo`, `Platform: linux`, the UTC date, a
`git status --porcelain` snapshot, a commit-signature instruction, a headless-mode note and any AGENTS.md / AGENT.md /
CLAUDE.md / CODEX.md and rules — all computed when the module loads. The task is the user message **verbatim**. 11
tools with `--auto` (`Read, Write, List, Bash, Fetch, Checklist, CheckBackgroundJob, AskQuestion, Edit, Exit, Skills`;
`Search` too if `rg` is on `PATH`; `MultiEdit` instead of `Edit` for model names matching gpt/claude/qwen/…), the
Bash description carrying the working directory. History: assistant `{role, content ("" when empty), tool_calls}`
with **reasoning never sent back**, argument text **`JSON.stringify(JSON.parse(text))`** (= Fausth's `model_order`)
or `"{}"` when the text never parsed; tool results `{role, content, tool_call_id}` as plain text (`Content of x:\n…`,
`Files in …`, Bash's stdout + `\nStderr: …`, tail-truncated to 1,000 lines / 50,000 characters **divided by the number
of calls in the reply**). Errors are plain sentences (`Tool bash not found`, `Required parameter "filepath" missing
for tool "Read"`, `Error executing tool Bash: Error (exit code 3): err`). Past ~121,000 estimated tokens (default
window 200,000) it asks for a summary inside the same conversation (a user message appended, tools still offered) and
continues from `[system, assistant(summary)]` — the task itself is gone — adding a `continue` user message if the
model would otherwise stop. No title, probe or other request to the endpoint; one fetch to `api.continue.dev/cn/info`.

## Not verified

- No live run against KIT. KIT streams reasoning as `reasoning_content`; `cn` ignores it, so nothing depends on it.
- Whether KIT accepts `reasoning_effort` (other entries send it).
- `Fetch`, MCP, background jobs, `--beta-subagent-tool`, image reads: read in the source, not run.
- A model whose streamed argument text is invalid at the end but had a valid JSON prefix mid-stream (the parser keeps
  the last prefix that parsed): from the source, not provoked (the stub sends arguments in one delta).
- The `/cn/info` fetch's exact behaviour in a container without `/etc/machine-id`.

## Rebuild notes (for phase 2, Fausth 0.7)

**Runner:** TypeScript on Fausth's TS engine, as OpenCode. `wire.ts` writes the body in the order above with
`JSON.stringify` (the SDK's), appends `extraBodyProperties` last (the `@continuedev/fetch` re-stringify), and sends
the recorded header set including `user-agent: ls/JS 5.23.2`.

**Argument text: `model_order`** (checked: `{"timeout": 30.0, "x": 1e2, "big": 12345678901234567890, "command": …
"command": "echo dup"}` went back as `{"command":"echo dup","timeout":30,"x":100,"big":12345678901234567000}`; `[1, 2]`
as `[1,2]`), **except** text that never parsed: `"{}"` (and an empty argument string: `"{}"`). The `"{}"` needs a host
step or `pre_check` `modify` with `args_text: "{}"` (as Mistral Vibe).

**What will be hard:**

1. **Compaction** drops the task: the new context is `[system, assistant(summary)]`, then the model's next turns; a
   stop right after compaction gets a `continue` user message. The summary request is an ordinary turn of the same
   conversation (same system prompt, same tools) with one user message appended. Fausth's `replace_context` needs a
   context made of an **assistant** message only (no user message at all).
2. **Parallel-call-dependent limits:** Bash (1,000 lines / 50,000 characters) and Read (5,000 lines / 100,000
   characters) divide their limits by the number of calls in the reply and append a note saying so. A tool's result
   depends on its siblings: the tool pack needs the reply's call count.
3. **State between calls:** `Edit` refuses a file not `Read` before in the run ("You must use the Read tool to read
   notes.txt before editing it."), `Read` marks it.
4. **Truncation before requests:** before every request, if the estimated input exceeds the window minus a 35 %
   output reserve, the newest messages are dropped (`pruneLastMessage`) until it fits — silently.
5. **Host values:** working directory (system prompt and Bash description), git repo flag and `git status
   --porcelain` at start-up, UTC date, AGENTS.md/CLAUDE.md/CODEX.md, `.continue/rules/*.md`, skills under
   `.continue/skills`, `.claude/skills`, `~/.continue/skills` (listed inside the `Skills` tool description), whether
   `rg` is installed (adds `Search`), `$SHELL` (Bash runs `$SHELL -l -c`, default `/bin/bash`), a `.env` in the working
   directory (loaded by `dotenv` at start-up).
6. **Endings:** an empty reply (no text, no calls) ends the run; `Exit` ends it with status 1; `AskQuestion` waits on
   a promise nothing resolves in headless mode, so Node runs out of work and the process **exits 0 after that call**
   (seen: one request, exit 0); a non-retryable HTTP error ends it with status 1.
7. Error texts with minified identifiers (`t.startsWith is not a function` for a non-string path) come from the
   bundle; replay takes them from the recording.

**Rows of `docs/gaps.md` it adds to:**

| Row | Continue CLI |
|---|---|
| Repair arguments before the schema check (in 0.7.0) | none for types; unparseable text becomes `{}` (the call then fails the required-parameter check) |
| No schema check at all | only required parameters are checked (`Required parameter "x" missing for tool "T"`); types are not (`{"filepath":5}` reached the tool) — third harness |
| A hook on the reply before its calls run (in 0.7.0) | an empty reply ends the run (no retry); after compaction a `continue` user message is sent (`post_response` `retry` with a nudge, `wrap: false`) |
| Compaction shapes beyond "one user message + newest n" | summary requested in-thread (tools offered); new context = one **assistant** message, task dropped; plus `continue` nudge |
| System prompt and tools in the `pre_request` input | the in-thread summary request reuses them (as OpenCode O6, Vibe) |
| Host values in the prompt (in 0.7.0) | cwd, git flag, git status, UTC date, AGENTS.md/CLAUDE.md/CODEX.md, rules, skills, cwd in a tool description |
| A decision that ends the run | `Exit` tool (status 1); empty reply; `AskQuestion` in headless |
| Argument text as the model sent it (in 0.7.0) | not needed: `model_order` (with `"{}"` for unparseable) |
| Engine texts with JSON-escaped values; the host's text for any engine failure | unknown tool `Tool <name> not found`, missing parameter, `Error executing tool <name>: <message>` |
| Calls left out of later requests | reasoning is never sent back (not a call; noted for the reasoning-replay setting) |

**New rows proposed:**

| Need | Continue CLI | Stand-in | Proposal |
|---|---|---|---|
| A tool's limits depend on the number of calls in the reply | Bash, Read divide their caps by the parallel-call count and say so | tool pack (the runner passes the count) | custom; tool packs get the reply's call count in their context |
| Silent pruning of the newest messages before a request | `pruneLastMessage` until the estimate fits | host before the engine | open; only if another harness does it |
| A context with no user message | after compaction `[system, assistant]` | none in 0.7 | `replace_context` with a `messages` list (review 2) must allow an assistant-only list |
| Body keys added by a config pass-through after serialization | `extraBodyProperties` appended last | `wire.ts` | custom (wire) |

## For the user

1. **`--auto` or not.** Without a Harbor adapter, decision 11's "what Harbor runs" has no answer. Headless `cn -p`
   without `--auto` leaves out `Write` and `Edit` (9 tools; Bash still allowed); `--auto` gives all 11. Every Harbor
   adapter runs its harness in auto-approve mode (Code Puppy `--yolo true`, OpenCode `--auto`). **Recommendation:
   `--auto`.**
2. **Effort.** Continue has no effort setting for OpenAI-compatible chat models (only Anthropic-style `reasoning` +
   budget). By decision 11 ("high effort set per harness through its own model settings"), the closest is the model's
   own `requestOptions.extraBodyProperties: {reasoning_effort: high}` (checked offline: appended as the last body
   key). Recommendation: use it; the alternative is no effort at all (as fx).
3. **Version check to api.continue.dev** (with a machine-id hash) has no off switch. It never reaches the model
   endpoint. Recommendation: leave it; telemetry proper (OTel) stays off unless `OTEL_*` is set, and the wrapper sets
   `CONTINUE_CLI_ENABLE_TELEMETRY=0` too (decision 11).
4. **Node version** is on the wire (`x-stainless-runtime-version`). Recommendation: pin Node 22.23.1 (what was
   captured) through nvm, as Harbor's own Node adapters install Node 22.
