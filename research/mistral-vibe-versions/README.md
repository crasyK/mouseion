# Mistral Vibe: the model-facing layer (round 7, part 1)

Research for a Mouseion entry (brief `docs/briefs/new-entry.md`, phase 1 only), done 2026-11-26 from source and from
Vibe's own code run offline. Scope: what Vibe sends to the model endpoint in a headless single-task run as Harbor
0.27.0 starts it (`vibe --auto-approve --trust --output text --prompt=<task>`, backend `generic`, Terminal-Bench, an
OpenAI-compatible Chat Completions endpoint). Nothing was committed; no model was called; every scripted command was
mine (`ls`, `echo`, `seq`, an edit of a scratch file), run in a scratch directory.

## Version: 3.1.5 (the user to confirm)

Not on the Harness Leaderboard. Latest release on 2026-11-26 is **3.1.5** (PyPI 2026-11-24 16:50 UTC; 3.1.0–3.1.5 in
November, roughly weekly).

| What | Value |
|---|---|
| Tag | `v3.1.5` → commit `fb7511a791f80516a57b06525707215b6a00ebd1` (2026-11-24 17:18 +0100, "v3.1.5 (#1630)"), tree `c06caf0a88386ec474992f12169b85b8faf8403f` |
| Wheel (what Harbor's x86-64 containers get) | `mistral_vibe-3.1.5-cp312-abi3-manylinux_2_28_x86_64.whl`, sha256 `ff9237c3457ef74341fd99f1847649d769d976f3f93bba2a31f950369303e7ca` (76.9 MB) |
| sdist | `mistral_vibe-3.1.5.tar.gz`, sha256 `b25ac4794a0c6da8a599d33407e9563c4c024a4be0744609e75910f8761ec28c` |
| Wheel vs tag | the Python of `vibe/` and `mistralai_vibe_local_harness/` equals the tag's (`vibe/`, `harness/runtimes/python/python/`), except a Sentry DSN filled into `vibe/observability/sentry.py` (ACP only). The wheel adds two binaries built from the tag's Rust: `vibe/_bin/vibe-rs` (189 MB, `vibe/cli-rust/`) and `mistralai_vibe_local_harness/_native.abi3.so` (67 MB, `harness/core/`). That the binaries match the source was not checked (no rebuild) |
| Repository | a release mirror: one squashed commit per version (`v3.1.4..v3.1.5` is one commit), so there is no development history to read |

**Dependencies: all 100 pinned exactly** in the wheel's metadata (`httpx2==2.16.0`, `mistralai==3.5.0`, …), so `uv tool
install mistral-vibe==3.1.5` resolves the same set any day (95 packages here). **No LiteLLM, no OpenAI SDK:** the
request is built by Vibe's own adapter and sent with `httpx2`. (Harbor's adapter imports LiteLLM on the host only to
look up prices for `config.toml`; none for this model.)

## Which program sends the requests (ADR 0016: "a Rust CLI is being added")

The Rust CLI is no longer being added: **in 3.1.5 the `vibe` command is the Rust binary.** `vibe` (console script
`vibe.cli.launcher:main`) only `exec`s `vibe/_bin/vibe-rs`; vibe-rs is "a thin client over `vibe-app-server`" over
newline-delimited JSON-RPC on stdio (ADR 0016, 0009) and in programmatic mode starts a Python **`vibe-app-server`**
child. That process hosts the session: the **Unified Harness** runtime (`mistralai_vibe_local_harness`, Python) with
its **Core** in Rust (`_native`, "deterministic context, legal transitions and Action planning", ADR 0002), the tools,
and the provider adapter (`mistralai_vibe_local_harness/vibe/adapters/generic/_openai_chat.py`) that writes the body
with Python's `json.dumps`. So Harbor runs the Rust CLI, but **every byte to the endpoint comes from Python**, from a
context the Rust core keeps. The older pure-Python loop is gone ("a hard default removes the fallback",
`vibe/_experimental_harness.py`). A Python runner fits.

## License

Apache-2.0 (`LICENSE`, "Copyright 2025 Mistral AI"; no NOTICE file). Quoting Vibe's prompts, tool texts or logic in
Mouseion needs the licence text kept and changes marked. **One exception:** the pinned dependency
`mistralai-vibe-harness==0.1.22` is **Proprietary** (its METADATA; a Mistral package with "twin" copies of some
runtime modules). The app server imports one error type from it; the request path checked here runs in the
Apache-2.0 `mistralai_vibe_local_harness`. Nothing from the proprietary package is quoted in this research or should
be copied into the entry.

## Files

| File | What |
|---|---|
| `harbor.md` | how Harbor 0.27.0 installs and starts Vibe (captured offline), the `config.toml` it writes, what the wrapper must change |
| `prompt-assembly.md`, `system-prompt-3.1.5.txt`, `system-prompt-3.1.5-git-agents-md.txt` | the 19 KB system prompt: harness guidance + Vibe's CLI prompt + project context + skills; host values `${CWD}`, `${VIBE_HOME}`, git, AGENTS.md |
| `tools-3.1.5.json` | the 10 tools as sent |
| `request-assembly.md`, `example-request-3.1.5.json` | the body (`json.dumps` default separators), streaming, reasoning sent back, ids, the `x-affinity` header, retries |
| `tool-results.md` | results as compact sorted JSON strings, the large-output file and excerpt, error envelopes |
| `side-calls.md` | none to the endpoint in programmatic mode; titles off; telemetry off |
| `compaction.md`, `compaction-instruction-3.1.5.txt`, `compaction-standalone-system-3.1.5.txt`, `compaction-continuation-3.1.5.json` | in-context summary request, standalone fallback, the rebuilt context; threshold 202,144 tokens |
| `memory.md` | AGENTS.md, scratchpad, session journal; nothing across Harbor trials |
| `drivers/` | the offline drivers and scenarios |

## Drivers (offline, the real program)

`drivers/vibe_run.sh <scenario> <work dir>` runs the wheel's own `vibe-rs` exactly with Harbor's arguments and
Harbor's `config.toml` (captured with `drivers/harbor_cmd.py`), `VIBE_HOME` and `HOME` in
the work dir, under `strace -f -e inject=connect:error=ENETUNREACH` (every `connect()` of every process fails; the only
attempt logged was glibc's nscd socket). vibe-rs launches its app-server through `VIBE_APP_SERVER_CMD` (vibe-rs's own
switch, used by source checkouts) as `drivers/vibe_app_wrap.py`: it blocks non-Unix sockets, replaces `httpx`/`httpx2`
transports with a recorder that answers from the scenario (vLLM-style SSE chunks, `reasoning_content` deltas,
tool-call deltas split in two, a usage chunk sized `len(body)/4`), then runs `vibe.app_server.stdio:main` as the
`vibe-app-server` script does. Tools ran for real (bash, read_file, edit, run_typescript) on my commands in the
scratch app directory. Scenarios (`drivers/*.json`): `text` (one answer), `tools` (8 requests: parallel calls, an
edit, a failing command, an unknown tool, unparseable arguments, `run_typescript`), `git` (a git repository with an
`AGENTS.md`, reasoning under vLLM's newer `reasoning` key, a 500 and a 429), `compact` and `compact2` (the window set
to 40,000 tokens to reach compaction: in-context, and the standalone fallback).

## Findings in one paragraph

Vibe sends one **streamed** `POST /chat/completions` per model call, body written by `json.dumps(payload,
ensure_ascii=False)` (spaces after `,` and `:`), keys `model, messages, temperature (0.2, Harbor's), reasoning_effort
("high", from config `thinking`), tools, stream, stream_options {"include_usage": true}`, headers
`user-agent: Mistral-Vibe/3.1.5` and `x-affinity: <session id>`. The system prompt is 19 KB: the harness's general
guidance (run_typescript, background processes, child agents, skills, "Current time"), Vibe's CLI instructions, the
surface note, the commit-message rule, `Absolute path`, a git snapshot, any AGENTS.md, connector groups, five built-in
skills and the built-in plugin with a path under `$VIBE_HOME`. The task is the first user message, verbatim. Ten
tools, among them `run_typescript` (an embedded TypeScript sandbox that can call `tools.file_system.*`,
`tools.process.*`, `tools.agents.*`) and `search_tool_functions`. History: assistant `{role, content?,
reasoning_content?, tool_calls:[{id, index, function{name, arguments}, type}]}` with **reasoning sent back** (only
when the stream used `reasoning_content`, which KIT's does) and arguments as streamed, but **`"{}"` for unparseable
arguments**; tool results `{role, content, name, tool_call_id}` whose content is the tool's result as compact JSON with
sorted keys, or, past 16,000 characters, a `<system>` note naming a saved file plus an ~8,000-character excerpt and an
inferred TypeScript type. At 202,144 estimated tokens (window unknown, assumed 262,144) it compacts in place: the
same request with the last result stubbed and a "CONTEXT CHECKPOINT COMPACTION" user message, then a new context of
three user messages (prefix, earlier user messages, `<compaction_summary>`) plus the in-flight call. No title, probe or
summary call in programmatic mode; retries resend the same body.

## Not verified

- No live run: KIT's streamed replies are taken from recordings (`reasoning_content` deltas, 447 streamed replies in
  Mouseion's recordings, never `reasoning`).
- The binaries were not rebuilt from source.
- Subagents, background processes, the stream-stall and output-limit recoveries, the repeated-failure stop, MCP:
  read in the source, not run.
- How `run_typescript` behaves inside a Terminal-Bench container (it ran here with no external runtime).

## Rebuild notes (for phase 2)

**Runner:** Python (the request is Python's `json.dumps` with default separators; Fausth's Python engine plus a
`wire.py` that re-dumps the engine's request that way, keys in `build_chat_payload` order). The Rust parts (vibe-rs,
the Core) decide *what* is in the context, not how it is written, so they become harness-file logic, not runner code.

**Argument text: `as_sent`, with one rewrite.** Earlier calls go back with the streamed `arguments` string unchanged
(spacing and key order kept), as mini-swe-agent and SWE-agent do; but arguments that don't parse go back as `"{}"`.
Neither `model_order` nor `sorted_ascii` covers it; `as_sent` (gaps row, into 0.7) does except for the `"{}"`
replacement, which needs a hook-level rewrite (`pre_check` `modify` with `args_text`, proposed in the "Repair
arguments" row) or a host step before the engine.

**What will be hard:**

1. **Size: a harness, not a loop.** 10 tools, of which `run_typescript` is a sandboxed TypeScript runtime with its own
   tool namespace (`tools.file_system.bash`, `tools.process.*`, `tools.agents.*` for child agents, `tools.vibe.todo`)
   and `search_tool_functions` is a discovery service over it. A static rebuild can declare them and stub the
   results; replay needs the results from the recording (the journal has them). Calls made *inside* `run_typescript`
   never reach the wire, so the recording only shows the program and its final value.
2. **Compaction** (`compaction.md`): an in-context summary request (system and tools kept, newest result stubbed, an
   instruction appended), a standalone fallback with another system prompt, a transcript rendering of the whole
   conversation, no tools and `reasoning_effort: "none"`, and a rebuilt context of three user messages around the
   earlier user messages and the summary plus the in-flight turn. Its trigger depends on the provider's reported
   usage. Reaching it in Terminal-Bench needs ~200k tokens; most runs won't.
3. **Large outputs to files:** past 16,000 characters a result is written under `$VIBE_HOME` and replaced by a
   `<system>` note, a middle-cut pretty-printed excerpt (~8,000 characters) and an inferred TypeScript type; the path
   holds the random session id. The excerpt and the type inference are algorithms to port (Rust `large_output/`).
4. **Results as sorted compact JSON** of each tool's structured output, errors in a `{"result":{"type":"error",…}}`
   envelope with serde_json's parse messages.
5. **Reasoning sent back** under `reasoning_content`, read from the field the provider config names.
6. **Host values:** cwd, git snapshot (branch, main/master, `git log --oneline -n`), AGENTS.md contents,
   `$VIBE_HOME` in the plugin path; the `x-affinity` session id header.
7. Retries resend the same body (host); stall/empty-reply/nameless-call retries are reply checks.

**Rows of `docs/gaps.md` it adds to:**

| Row | Vibe |
|---|---|
| Argument text as the model sent it | `as_sent` (third harness), plus `"{}"` for unparseable arguments |
| Repair arguments before the schema check | the `"{}"` replacement of unparseable arguments in the history |
| Compaction shapes beyond "one user message + newest n" | in-context request with a stubbed newest result + appended instruction; standalone fallback (own system, transcript, no tools, effort `none`); new context = 3 user messages + verbatim earlier user messages + the in-flight turn. Needs `replace_context` with a `messages` list and the in-context request with system and tools (O6) |
| System prompt and tools in the `pre_request` input | the in-context summary request reuses them (as OpenCode's O6) |
| Host values in the prompt | cwd, git, AGENTS.md, `$VIBE_HOME` (fixed `${VAR}` set, into 0.7) |
| Engine texts with JSON-escaped values; the host's text for any engine failure | unknown tool and invalid-JSON results are JSON envelopes with serde messages |
| A hook on the reply before its calls run | empty replies and nameless calls are retried (re-sent unchanged), a reply cut at `length` is discarded and re-asked with feedback (up to 6) |
| A decision that ends the run | the repeated-identical-failure stop (`max_identical_tool_failures`, off unless set) |

**New rows proposed:**

| Need | Vibe | Stand-in | Proposal |
|---|---|---|---|
| Body written with Python's default `json.dumps` separators | `", "` / `": "` | `wire.py` | custom (wire) |
| Tool results stored as files, an excerpt in context | large-output policy (16,000 characters, excerpt, inferred type) | the tool pack writes the file and the excerpt | custom for now; a `large_output` tool-result policy if another harness does the same |
| A tool that runs programs which call other tools | `run_typescript` with `tools.*` | stub, results from the recording | out of scope for Fausth (an environment feature); note as a family trait |
| A provider-specific reasoning field name | `reasoning_field_name` | `wire.py` | covered by Fausth's reasoning replay if the field name is a binding setting |
