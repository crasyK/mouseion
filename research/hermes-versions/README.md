# Hermes Agent 0.22.6 (and 0.22.1): the model-facing layer

Phase 0 of Mouseion's second entry (`docs/plan-hermes.md`). Done 2026-11-25 from source. Scope: what Hermes sends to
the model endpoint (and any other endpoint) in a headless single-task run as Harbor 0.27.0 starts it:
`hermes --yolo chat -q "<task>" -Q --model <m> --provider <p>`, Terminal-Bench, an OpenAI-compatible provider. TUI,
messaging gateways and integrations are out of scope except where they change those bytes. Nothing was committed;
no Hermes agent loop, CLI session, gateway or tool was started; no model was called.

## Sources

**Canonical repo:** https://github.com/NousResearch/hermes-agent (the URL Harbor's adapter installs from).

| Version | Tag object | Commit | Commit date | GitHub release |
|---|---|---|---|---|
| 0.22.6 | `v0.22.6` `49138a605822a48a0cc4824a7723f09276786861` | `f0d94882e89ab8d4098b5bb2f166adfb9ee0a0ab` | 2026-11-02 | 2026-11-02 (notes: "rolls up the ~776 PRs merged since v0.22.5") |
| 0.22.1 | `v0.22.1` `28106ea1a3230177edb30a0a4e8a099d839bbc2f` | `297552a9d646119871391d202509822cd86330df` | 2026-10-14 | 2026-10-14 (v0.22.2's notes: "v0.22.1 was built from the wrong commit. It shipped unreleased gateway work") |

**Packages:** none to hash. PyPI's `hermes-agent` stops at 0.19.0, the GitHub releases carry no assets, and
`setup.py` refuses to build wheels outside Nix ("Hermes is distributed via the shell installer, Docker image, or
Nix"). Harbor installs from git: `install.sh --skip-setup --branch v0.22.6`, with `install.sh` fetched from `main`
(`harbor.md`). The commit hashes above are the identity. Python deps are exact-pinned in `pyproject.toml`/`uv.lock`
(`openai==2.54.0`, `httpx==0.28.1` in 0.22.6; `openai==2.24.0` in 0.22.1); Hermes runs on Python 3.14.

**Harbor:** `harbor==0.27.0` wheel, sha256 `79c4eea06e02229e36d85a584b447c907f936b52c02368ded9d0a1bb27bd3a00`
(Apache-2.0), adapter `harbor/agents/installed/hermes.py`.

**Ground truth used for checks:** the board trial
`data/board-samples/trials/runs/20261109-165232-glm-5-3-flash-full-low-9d42/terminal-bench-2.1/regex-log__jqWymMe`
(Hermes 0.22.1 via the leaderboard's own adapter): its session export (stored system prompt, messages, tool calls),
`hlb-meter.jsonl` (every request's path and byte size) and `hlb-record.jsonl` (message texts).

Downloads (untrusted, read only) were in the session scratchpad, `scratchpad/hermes-r/`: shallow clones
`repo-0.22.6`, `repo-0.22.1`, the Harbor wheel and its unpacked copy, the release notes, and a Python 3.14 venv with
0.22.6's locked dependencies (the repo itself not installed). Driver scripts in `scratchpad/hermes-r/scripts-main/`
called Hermes's prompt, tool and request builders with a stand-in agent object, a scratch `HERMES_HOME` holding
Harbor's config, and every non-Unix socket blocked; request bytes were written by the OpenAI SDK into an in-process
`httpx.MockTransport`. Source paths below are relative to the repo root.

## License

MIT, unchanged between the two tags (repo `LICENSE`; `pyproject.toml`: `license = "MIT"`). Copying or quoting the
prompts, tool texts or logic requires keeping this notice:

```text
MIT License

Copyright (c) 2025 Nous Research

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Harbor is Apache-2.0 (its notice applies to anything copied from the adapter).

## Files

| File | What | Built from |
|---|---|---|
| `harbor.md` | how Harbor 0.27.0 installs, configures and runs Hermes; which `--provider` and wire each Harbor invocation gives; what a Mouseion wrapper needs | `harbor/agents/installed/hermes.py`, `agent_auth_resolution.py`, `cli/*.py`; Hermes `hermes_cli/runtime_provider*.py`, `providers.py`, `scripts/install.sh` |
| `system-prompt-0.22.6.txt` | the system prompt as a Harbor run renders it (no code workspace), host values as `${…}` | `agent/system_prompt.py`, `agent/prompt_builder.py`, `agent/oneshot_footprint.py`, `tools/env_probe.py`, the bundled skills |
| `system-prompt-0.22.6-coding-workspace.txt` | the same when the task's cwd is a code workspace (coding brief + git snapshot) | `agent/coding_context.py` |
| `system-prompt-0.22.1.txt`, `system-prompt.diff` | the board's recorded 0.22.1 prompt (same placeholders) and the diff to 0.22.6 | board session export |
| `prompt-assembly.md` | tiers, order and sources; what is frozen; what varies with config, cwd and container; how the rendering was checked | as above |
| `tools-0.22.6.json` | the `tools` array as sent (19 entries, Hermes's order), pretty-printed; Hermes sends compact JSON with the same key order | `model_tools.py`, `toolsets.py`, `tools/registry.py`, `tools/*.py`, `tools/tool_search.py`, `tui_gateway/agent_factory.py` |
| `tools-0.22.1.json`, `tools.diff` | the same render for 0.22.1 (**not verified**, see below) and per-tool differences | |
| `tool-results.md` | result envelopes, caps and truncation notices, error texts (unknown tool, malformed or invalid arguments), text Hermes injects into results, parallel calls | `tools/*`, `agent/tool_executor.py`, `agent/turn_tool_validation.py`, `agent/conversation_loop.py`, `tools/tool_result_storage.py` |
| `request-assembly.md` | body keys and order, serialisation, message shapes, reasoning replay, tool-call ids and argument text, reasoning effort, `max_tokens`, retries and nudges, headers | `agent/transports/chat_completions.py`, `agent/chat_completion_helpers.py`, `agent/turn_context.py`, `agent/turn_request_assembly.py`, `agent/message_sanitization.py`, `plugins/model-providers/custom/` |
| `example-request-0.22.6.json` | first request for Terminal-Bench `regex-log` (thinking `high`, placeholder system prompt) and the second request's new messages, in Hermes's key order; pretty-printed, while the wire is compact UTF-8 JSON (47,179 bytes) | rendered through the transport and the OpenAI SDK |
| `side-calls.md` | model-list and server-type probes and their schedule, the title call (prompt and body), other auxiliary calls, requests to other hosts | `agent/model_metadata.py`, `agent/usage_pricing.py`, `agent/title_generator.py`, `agent/auxiliary_client.py` |
| `compaction.md` | trigger rule and window source, the summary request (prompt verbatim), what is kept, the history afterwards, failure paths | `agent/context_compressor*.py`, `agent/conversation_compression*.py`, `agent/model_metadata.py` |
| `memory.md` | memory and skills: storage, tools, prompt blocks, session search, background review, what persists; carrying it between Harbor trials | `tools/memory_tool*.py`, `agent/memory_*`, `tools/skill*`, `tools/session_search_tool.py`, `agent/background_review.py` |

`compaction.md`, `memory.md` and `tool-results.md` were written by two forked research agents of this session with the
same rules (source, offline rendering, no model calls); their conclusions are summarised below.

## What was verified against the board (0.22.1)

| Item | Check | Result |
|---|---|---|
| System prompt | the rendering method applied to v0.22.1 with the board's config vs the stored `system_prompt` | **byte-identical** (15,591 chars, after substituting host values) |
| Message replay rules | the board's four main requests rebuilt from its session export with Hermes's history rules, sized by the OpenAI SDK | request-to-request growth **identical** (13,560 / 1,329 / 1,852 bytes): reasoning sent back twice, sorted compact arguments, tool message shape all confirmed |
| Title call | rebuilt body vs meter | **2,354 bytes, identical** (no `max_tokens`, `reasoning_effort: "none"`, `response_format` json_schema) |
| Probe sequence | `detect_local_server_type` waterfall vs meter | same five paths in the same order, then `/v1/models` |
| Compaction thresholds | the tag's threshold code for 262,144 and 1,048,576 | 196,608 (75%) and 524,288 (50%), the board's values (`compaction.md`) |
| Tools | absolute request sizes | **off by a constant** (+94 bytes with `cronjob_manage` deferred-listed, −25 without): one environment-dependent tool description differs; not resolved |

## The board's Hermes observations, explained

- **~19 model-list probes per trial.** Hermes treats loopback, private and Tailscale hosts as local. For an unknown
  local server it runs a server-type waterfall (`GET /api/v1/models`, `/api/tags`, `/v1/props`, `/props`,
  `/version` on the URL minus `/v1`) and then `GET <base>/models`; a negative verdict is cached for 300 s and
  `/models` for 300 s, per process, with no disk memo for local hosts. Every main response is priced through
  `fetch_endpoint_model_metadata`, so `/models` (and the waterfall) come back on the first response after each
  5-minute window; Ollama's `POST /api/show` joins when `/models` lacks a context length. The closing `/v1/models`
  most likely comes from Harbor's `hermes sessions export` process. (`side-calls.md` §1)
- **A closing title call in 73% of trials.** For a self-hosted route (`custom`), the title request is held until
  the turn ends, so in a one-turn run it follows the last reply; it runs on a gateway thread after the CLI has
  printed the answer. Body: system title prompt + the first 1,000 characters of the task, `reasoning_effort: "none"`,
  JSON-schema `response_format`, not streamed. (`side-calls.md` §2)
- **Compaction at 75% of 262k and 50% of 1M.** Trigger = `(window − max_tokens) × p` with `p = 0.50`, raised to
  0.75 for windows under 512K, floored at 64,000 tokens; Harbor sets no `max_tokens`. The window comes from config,
  else the endpoint's `/models`, else local-server probes, else a built-in catalog (`kit.glm-5.3-flash` matches GLM
  at 1,310,720 → trigger 655,360), else 256,000. The summary request asks for about 14,000 tokens with no output cap
  (hence 12-20k-token summaries). Windows under 64,000 are refused at start. (`compaction.md`)
- **A first request of ~12k tokens.** The 19 tool schemas are 33.8 KB of compact JSON (about two thirds of the
  first request) and the system prompt is about 12-16k characters; the board's first request was 50,501 bytes,
  11,727 tokens.
- **Tool output capped near 50k.** The terminal keeps a 50,000-character window, 40% head / 60% tail, with
  `... [OUTPUT TRUNCATED - N chars omitted out of T total] ...` and a `truncation_note`; `execute_code` caps stdout at
  50,000 bytes; any single result is further limited to `min(100,000, 0.15 × window × 4)` characters, above which
  it is replaced by a `<persisted-output>` preview. (`tool-results.md` §3)

## How Harbor 0.27.0 runs it (short)

- `-m openai/<m> --base-url <url>` alone gives `--provider openai-api`, which Hermes routes to the OpenAI
  **Responses** API (`POST <url>/responses`), not Chat Completions. **Add `--api-format openai_chat_completions`**: it
  writes a `custom_providers` profile and passes `--provider custom:runtime` (provider `custom`, Chat Completions,
  as on the board).
- Harbor passes no `--reasoning`: the request carries `reasoning_effort: "medium"` (the custom profile's default).
  Thinking `high` needs a wrapper flag.
- Config is rewritten each trial with memory off; `HERMES_HOME=/tmp/hermes`; the CLI starts a gateway daemon that runs
  the turn and stays up to 600 s idle; `hermes sessions export` runs afterwards.
- Mouseion's recording proxy refuses and does not record paths outside `/r/<id>/v1/...`, so most probes would be
  lost; the recorder needs to log them for a wire-identity verdict. (`harbor.md`, `side-calls.md`)

## What matters most for a byte-identical rebuild

1. **Tool list and order**: 16 tools sorted by name, then the `tool_search`/`tool_describe`/`tool_call` bridge whose
   description embeds a catalog of the six deferred tools; schemas fixed per session. Some entries depend on the
   container (vision route, browser header, TTS, web keyless tier).
2. **Argument text**: Hermes sends tool-call arguments back re-serialised with **sorted keys**, compact separators and
   `\uXXXX` escapes (`json.dumps(..., separators=(",", ":"), sort_keys=True)`), not in the model's key order.
3. **Reasoning replay**: every earlier assistant turn carries its reasoning under both `reasoning` and
   `reasoning_content` (provider `custom`); `content` stays `""` on tool-call turns.
4. **Whitespace**: every string `content` (system, user, assistant, tool) is `.strip()`ed on the wire.
5. **Call ids**: the provider's own; tool messages are `{role, content, tool_call_id}` (no `name`).
6. **Tool results**: JSON envelopes per tool (`json.dumps(ensure_ascii=False)` with default separators), Hermes's
   truncation notices, `<persisted-output>` spill blocks, `[Tool loop warning: …]` notes, untrusted-content wrappers.
7. **Error paths**: unknown tool → `Tool '<n>' does not exist. Available tools: …`; malformed JSON → the request is
   silently re-sent twice, then `Error: Invalid JSON arguments. <CPython 3.14 JSONDecodeError text>. …`; cut-off
   arguments end the run; invalid calls in a mixed batch are answered before the valid calls run.
8. **System prompt host values**: date and zone, kernel, home, cwd, the Python toolchain line, and for code
   workspaces a git snapshot; the skills index from the synced bundled skills.
9. **Compaction**: keeps the first three messages and a tail, inserts the summary as a message with a fixed preamble,
   appends a restated task, rebuilds the system prompt; the summary request has no system message, no tools, no
   `max_tokens`, no reasoning field.
10. **Side calls**: probes (paths, order, TTLs, 404 caching), the post-run title call, and the export process's
    request: they belong to the wire verdict.

**Fausth 0.6 (as planned) against these:** declared tool order covers 1; the provider's call ids cover 5; error texts
wordable in the harness file cover the unknown-tool and invalid-JSON texts in 7, but not the silent double re-send,
the run-ending cut-off case or the interpreter's exact `JSONDecodeError` wording (a host or tool concern);
`replace_context` with `keep`/`wrap: false` and `usage` plus reasoning in the `pre_request` input cover the trigger
and the kept tail in 9, but **not** the kept head before the summary, the rewritten (pruned) kept messages or the
restated task after the tail. **"Arguments in the model's key order" is the opposite of what Hermes does (2)**: the
copy needs sorted keys with ASCII escapes, so the argument-text rule must be choosable per harness (0.5's canonical
sorted form is close, but differs on non-ASCII text if it follows JCS). Items 3, 4 and 6 are host wire and tool-pack
work as in pi's `wire.ts`/`tools.ts`; 8 is host-filled as pi's `${CWD}`; 10 needs host-side code (no event exists
after the run's last reply).

## 0.22.1 → 0.22.6 changes that touch the wire

| Part | Change |
|---|---|
| System prompt | help pointer reworded; mid-turn steering section dropped in one-shot runs; `skill_manage` guidance line added; CLI hint loses the cron sentences; one-shot skills header loses "do not create or edit skills"; skills index without category descriptions, one-skill categories collapsed, 15 bundled skills removed and one added (`system-prompt.diff`) |
| Tools | one-shot runs drop `clarify` (0.22.1 kept it) and keep `skill_manage` (0.22.1 pruned it); descriptions of `browser_exec`, `delegate_task`, `search_files`, `skill_view`, `terminal`, `web_extract`, `web_search`, `tool_search` changed (`tools.diff`) |
| Tool results | `<persisted-output>` recovery sentence; `terminal` trailing `&` now backgrounds; small web/skill/write-guard texts (`tool-results.md` §8) |
| Requests | unchanged shape; OpenAI SDK 2.24.0 → 2.54.0 (headers) |
| Compaction | same rule, prompt and request; tail budget also capped at half the threshold (same result at ≥64K windows); opt-in `compression.prepare_ahead` (`compaction.md`) |
| Side calls | same probes and title call |
| Memory | storage and gating unchanged in substance (`memory.md`) |

## Memory in one paragraph

Built-in memory is two files under `HERMES_HOME/memories/`, `MEMORY.md` (2,200 chars) and `USER.md` (1,375), written
only by the `memory` tool and read into the system prompt once, when the agent is built (re-read only at a
compaction). Skills live in `HERMES_HOME/skills/` (bundled ones synced in at every start, agent-made ones written by
`skill_manage`). Sessions and full-text search live in `state.db`. In `-q` runs the background review that would save
memory automatically is off, so memory grows only from the model's own calls. Harbor's config turns memory off. To
carry it between trials: enable `memory.memory_enabled` (and `user_profile_enabled`) in a wrapper config, keep
`HERMES_HOME=/tmp/hermes`, and carry `/tmp/hermes/memories/` and the whole `/tmp/hermes/skills/` (with its
`.bundled_manifest`) by copy in/out or `--mounts` with `-n 1`; carry `state.db` only deliberately (it lets
`session_search` find an earlier trial's answer); never the `/models` and window caches. (`memory.md`)

## Not verified

- No live Hermes run: all bytes are from the tags' code driven offline; recording run 1 is the real check.
- The 0.22.1 tool schemas (constant 25-94-byte offset against the board), hence which environment-dependent tool
  descriptions a Harbor container produces for 0.22.6 (`prompt-assembly.md` §5).
- Which Terminal-Bench tasks trigger the coding posture (their `/app` contents were not inspected).
- The first-message onboarding note: present in code, absent on the board, gate not identified
  (`request-assembly.md` §3).
- Headers beyond the SDK defaults; the read-timeout value.
- Probe and side-call timing across the CLI, gateway and export processes; release-check and telemetry traffic to
  other hosts (`side-calls.md` §6).
- Compaction on a real run, the summary's reasoning effort on KIT, and which config route pins the window
  (`compaction.md`).
- Harbor's Responses route (`--provider openai-api`) beyond identifying it.
