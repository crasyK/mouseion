# Goose 1.61.1: the model-facing layer

Phase 1 of a round-5 entry (`docs/briefs/new-entry.md`). Goose is not a descendant of an entry we have: it is in round 5
as the **Rust engine's second entry**. Done 2026-11-26 from source and the released binary, offline. Scope: what Goose
sends in a headless single-task run **as Harbor 0.27.0's `goose` adapter starts it** (`goose run --recipe … --output-
format stream-json`), Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. The binary only ever talked to a
scripted stub on `127.0.0.1` under the network jail; no model was called; nothing was signed in to.

**Version (for the user to confirm):** the survey's 1.61.0 (2026-11-25) is superseded by **1.61.1** (GitHub release
2026-11-26 00:09 UTC; bug fixes for session import and the desktop app, nothing in this layer by its notes). The
brief's rule (latest stable when the round starts) gives 1.61.1. Goose releases about weekly.

## Sources

| What | Pin |
|---|---|
| Canonical repo | https://github.com/aaif-goose/goose (AAIF / Linux Foundation, ex-`block/goose`; Harbor still downloads from `github.com/block/goose`, which redirects) |
| Tag | `v1.61.1` → `66a0e6ce7c1cbe7da735779adcbf2035144f2906` (2026-11-26 10:12 +11:00, "Merge commit from fork") |
| Release archive (what was run) | `goose-x86_64-unknown-linux-gnu.tar.gz` sha256 `f578c76447adf07f561201f1984318accc8f907f53e8bc07c350fe31b9c4264b` (computed; the release lists no digest for it) → one binary `goose` |
| Crates | `goose` (agent, sessions, platform extensions, providers glue), `goose-cli`, `goose-mcp`, `oi-kit-providers` + `oi-kit-provider-types` (request formats), `oi-kit-context-management` (compaction), … (workspace `Cargo.toml` version 1.61.1) |
| Harbor 0.27.0 adapter | `harbor/agents/installed/goose.py` |

## License

Apache-2.0 (`LICENSE`; workspace `license = "Apache-2.0"`). Quoting prompts or tool texts needs the licence and a
notice of changes; there is no NOTICE file at the root.

## Method

As for omp and Prime Agent (`../omp-versions/README.md` §Method): the release binary under the seccomp jail, the
scripted SSE stub, `env -i` with a scratch `HOME`. `drivers/run1.sh` reproduces Harbor's adapter: `~/.config/goose/
config.yaml` exactly as `configure()` writes it, `~/runtime-recipe.yaml` exactly as `_create_recipe_yaml` dumps it
(PyYAML 6.0.1, the instruction as `prompt`), the env of `run()` (`GOOSE_MODEL`, `GOOSE_PROVIDER=openai`,
`OPENAI_HOST`, `OPENAI_API_KEY`, `GOOSE_THINKING_EFFORT=high`, `XDG_DATA_HOME`, `XDG_STATE_HOME`) and the command
`goose run --recipe ~/runtime-recipe.yaml --output-format stream-json`.

| Run | What it shows |
|---|---|
| `g1` | Harbor's env as is (`OPENAI_HOST` = the base URL **with `/v1`**): requests go to `/v1/v1/models` and `/v1/v1/chat/completions` |
| `s1` | `OPENAI_HOST` without `/v1`; parallel calls (shell, tree, write, edit), unknown tool, malformed JSON, wrong type, 20,000-line output, todo |
| `s2` | `GOOSE_CONTEXT_LIMIT=64000`, reported usage 58,040 → in-thread compaction |
| `p2` | a declarative provider with `reasoning: true`: still no `reasoning_effort` |
| `p3` | a declarative provider with `request_params: {"reasoning_effort": "high"}`: `reasoning_effort` sent |

`drivers/goose-render.py` wrote this folder's files (host values as `${CWD}`, `${TIME}`, `${TMPDIR_SPILL}`).

## Files

| File | What |
|---|---|
| `system-prompt-1.61.1.txt` | the system message (3,978 chars, no host values) |
| `first-messages-1.61.1.txt` | the first user message: the recipe prompt + a `<turn-context>` block |
| `prompt-assembly.md` | how the prompt, the extensions and the turn context are built |
| `tools-1.61.1.json` | the 8 tools as sent, in order (alphabetical; 5,891 bytes compact) |
| `request-assembly.md`, `example-request-1.61.1.json` | URL, headers, body, messages, argument text, reasoning; examples incl. compaction |
| `tool-results.md` | result texts, errors, caps; results in completion order |
| `side-calls.md` | the `/models` probe, models.dev, naming (none with a recipe), compaction |
| `compaction.md`, `memory.md`, `harbor.md` | |

## What Goose sends (short)

At start, with the built-in `openai` provider and no `GOOSE_CONTEXT_LIMIT`, a `GET <host>/v1/models` (with the key).
Then one streamed Chat Completions request per step: `{"model","messages","tools","tool_choice":"auto","max_tokens":
131072,"stream":true,"stream_options":{"include_usage":true}}` — **no `reasoning_effort`** for this model whatever
`GOOSE_THINKING_EFFORT` says, and `max_tokens` from Goose's canonical model registry (GLM 5.3 Flash's output limit).
Headers: `agent-session-id: <YYYYMMDD_N>`, the key, no User-Agent. A 3,978-char static system prompt (identity, turn-
context rules, the recipe's instructions, extension instructions for analyze, developer, todo, two skills); the first
user message is the task followed by a `<turn-context>` block (time to the minute, cwd, todo notes), and a new
`<turn-context>` user message is appended whenever the todo notes change. Eight tools. Assistant turns carry `content`
(null when only calls), `tool_calls`, then `reasoning_content`; tool results come back **in the order the calls
finished**, not the order made. Past 80 % of the context limit the history is summarised in-thread (the same request
plus a summary instruction) and replaced by `[summary as user, a fixed assistant line, the last user message]`. No
title or other side request in a recipe run.

## Rebuild notes

**Existing rebuild to reuse:** none (not a descendant). The Rust runner is new work on `fausth/engines/rs/`; Codex's
and Grok Build's round-2/3 research (Rust, if their runners exist by then) are the nearest wire code.

**Rows of `docs/gaps.md` this adds to:**

| Row | Goose |
|---|---|
| Repair arguments before the schema check | no repair: a wrong type is an error result (`Error: Failed to parse arguments: invalid type: integer \`5\`, expected a string`) |
| A hook on the reply before its calls run | **yes**: a call whose arguments don't parse is **renamed** to `unparseable_tool_call` with `{}` before it enters history, and answered with a fixed error text |
| Compaction shapes beyond "one user message + newest n" | in-thread summary request (needs `system`, `tools` in the hook input: OpenCode's O6); replacement `[user: summary, assistant: fixed continuation text, user: last user message + a fresh turn context]` |
| Host values in the prompt | none in the system prompt; time (minute) and cwd in `<turn-context>` user text |
| A hook's user text without the wrapper | `<turn-context>` blocks and the compaction texts are Goose's own |
| System prompt and tools in the `pre_request` input | the compaction request re-sends system prompt and tools |
| Tool-name aliases | the `unparseable_tool_call` rename (a name the model never sent) |
| Engine texts with JSON-escaped values; host text for engine failures | unknown tool: `Tool 'x' was not available in this request. Available tools: [a, b, …].`; parse failure text names the received characters |
| Calls left out of later requests | no |

**New rows proposed (not added to `docs/gaps.md`):**

| Need | Goose | Stand-in | Proposal |
|---|---|---|---|
| **Tool results in completion order** | results of parallel calls are appended as each finishes (`tree` before `shell`; the parse error last) | the host orders results as recorded | engine option `results_order: call \| completion` (completion = the host supplies the order) |
| **A user message added between steps when state changes** | a `<turn-context>` user message after the tool results whenever the todo notes changed | `post_tool` hook adds context (unwrapped) | covered by `add_context` with `wrap: false` (O4) + a trigger on tool-state change |
| **Argument text of an unparseable call** | name `unparseable_tool_call`, arguments `"{}"` | host rewrites the call before the engine | as omp's diagnostic-object row: a third `argument_text` form or `pre_check modify` with `tool` and `args_text` |
| **Effort not expressible through the adapter** | `reasoning_effort` only for models Goose's registry calls OpenAI reasoning models; otherwise only via a declarative provider's `request_params` | wrapper writes a declarative provider | none (wrapper) |
| **A keyed probe at start** | `GET <OPENAI_HOST>/v1/models` with the bearer key when the context limit is unknown | recorded side request | none (wire; the replay serves it) |

**Argument text form for earlier calls:** `model_order` (re-serialised: `{"command": "x"}` → `{"command":"x"}`), and the
rename above for unparseable ones.

## For the user

- **Version:** 1.61.1 (released hours before this work), not the survey's 1.61.0.
- **Harbor's adapter cannot be used as is** (`harbor.md`): (1) it puts the whole base URL into `OPENAI_HOST`, and
  Goose appends `/v1/chat/completions`, so with our `…/r/__TRIAL__/v1` base URL every request goes to
  `…/v1/v1/chat/completions`; (2) its effort setting (`GOOSE_THINKING_EFFORT`) has no effect for `kit.glm-5.3-flash`:
  Goose sends no `reasoning_effort` (so KIT's default effort applies). Proposal: our wrapper strips `/v1` from
  `OPENAI_HOST` (or passes the base URL without it), and — the user's decision — either records Goose as Harbor runs
  it (no effort field; conservative, "as shipped under Harbor") or adds a declarative provider with
  `request_params: {"reasoning_effort": "high"}` (matches the other entries' effort; changes the provider name only).
  Recommendation: the declarative provider, so the round's runs share an effort, if the user accepts a wrapper that
  goes beyond Harbor's knobs.
- **Rust runner:** Goose is the Rust engine's second entry; its quirks (completion-order results, the rename, the
  turn-context messages) are host behaviour around an otherwise plain Chat Completions loop.
