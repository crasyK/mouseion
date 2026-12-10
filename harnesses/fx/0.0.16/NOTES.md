# fx 0.0.16

> **Licence and attribution.** This entry is derived from fx 0.0.16 (Apache-2.0; Copyright 2025 Vercel, Inc.). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [vercel-labs/fx](https://github.com/vercel-labs/fx), tag `v0.0.16`, commit
`481104fdbc247aab4e987e875402dc735e82642e`; the release binary `fx-linux-x86_64.tar.gz` (sha256
`f0fb822c7be546c80bcc89d50521bc1454435e0c6f586e8420c4e2b84fa80599`, the same bytes as
`https://releases.fx.sh/v0.0.16/fx-linux-x86_64.tar.gz`), `fx` sha256
`b8670dcc121b4289e2bdcd2a3e226fd64e3def53c976c42b42de72ee69f66cae` (`fx status`: `build_revision 481104fdbc24`).
Zig 0.17. Apache-2.0, "Copyright 2025 Vercel, Inc.": the prompt, context, tool and error texts in `harness.yaml`,
`subagent-run.yaml`, `tools.py` and `wire.py` and the ported logic keep that notice (full text in
`../../../research/fx-versions/README.md`). Research: `../../../research/fx-versions/`.

**Scope:** what Harbor 0.27.0's `fx` adapter runs (the board's adapter: agent `fx`, stable channel; `fx-dev` would
upgrade to the dev channel): `fx ask --yolo --json -- <task>` with a configured `openai-chat-completions` provider
(`FX_PROVIDER=runtime`), `FX_MODEL=kit.glm-5.3-flash`, no effort, no window, through Mouseion's forwarder
(`runs/2026-11-27-fx-rec1/`). The main loop, its recovery and loop-stop rules, and `subagent` children (`action:
run`). Not in scope: the TUI, MCP, skills, the auto-permission reviewer (`--auto`), the Vercel gateway route.

**Runner:** Python (the user's decision 7: no Zig engine). fx's Zig writer hand-writes the body; for valid Unicode,
Python's `json.dumps(…, ensure_ascii=False, separators=(",", ":"))` on dicts in fx's key orders gives the same bytes
(research `request-assembly.md` §6, and every request of the static check). **Fausth:** engine 0.7.0's Python package
(`../fausth/engines/py`, editable in Mouseion's venv).

| File | What |
|---|---|
| `harness.yaml` | the rebuild: fx's prompt, its six context messages as `session_start` hooks, the 14 tools (schemas as sent, notes on each tool's answers as comments), fx's error wording in `texts`, the continuation and repair hooks, no limits (written by `checks/build_yaml.py`; the file of record) |
| `subagent-run.yaml` | the child of `subagent` with `action: run`: the same prompt, the first five context messages, 13 tools (no `subagent`) |
| `wire.py` | fx's request body from the engine's request (`main_body`, `split_system`, the call-id projection) and fx's stream reducer (`parse_stream`: what fx accepts, keeps and rejects) |
| `tools.py` | fx's texts and rules the host needs: the failure JSON for arguments that aren't JSON, the argument repairs, the loop stops after a batch; the tools themselves are stubs that refuse |
| `run.py` | the bare runner: `replay` checks a recording (main and child requests), `live` runs a task (never run) |
| `checks/` | `static_check.sh` (the check below), `capture.py` (the binary through the forwarder and a test recorder to `kit_stub.py`), `scenarios/` (15), `build_yaml.py`, `fwd_check.py`, `tamper.py`, `board_check.py` |

```bash
cd mouseion
.venv/bin/python harnesses/fx/0.0.16/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/fx/0.0.16/run.py live --task "..." --base-url <url> --model <id> --no-tools   # never run
# the static check: the release tarball (curl -fsSLo <scratch>/fx.tgz https://github.com/vercel-labs/fx/releases/download/v0.0.16/fx-linux-x86_64.tar.gz)
harnesses/fx/0.0.16/checks/static_check.sh <scratch>/fx.tgz <scratch>
```

## Status (2026-11-26 night)

- **Static check: ALL OK** (`checks/static_check.sh`, ~25 s), on the unpatched release binary (sha256-pinned):
  - the forwarder: the shipped `mouseion-fwd` is the source's static build (same bytes); 307 KB of every byte value
    and a 73 KB chunked event stream pass unchanged both ways, a half-close and a hang-up are passed on, its log has
    byte counts only;
  - `harness.yaml` and `subagent-run.yaml` equal what `build_yaml.py` makes from the binary's texts;
  - 15 scenarios, each fx 0.0.16 itself in a network jail (loopback only, DNS refused; every jail log empty) →
    `mouseion-fwd` → a test `proxy/recorder.py` → `kit_stub.py` (KIT's stream shape); every recording replays
    **token-identical, byte-identical and wire-identical, 37 of 37 requests**: `s01` reasoning, content, spaced and
    escaped argument texts, parallel calls, write/read/shell results, non-ASCII; `s02` an unknown tool, a truncated
    argument text, shell without `action` and inside `{"request": …}` (both repaired and shown repaired), a
    non-portable call id, a missing file, a failing edit repeated (fx's escalation suffix); `s03` HTTP 500/503/502
    re-sent; `s04` the continuation after two silent tool steps; `s05`, `s12` streams cut before their end (clean end
    and dropped connection: fx ends its run); `s06`, `s07` `finish_reason: length` with and without a call (fx ends
    its run); `s08` a failing shell call repeated in the next batch (fx's loop stop); `s09` three batches of malformed
    arguments (loop stop); `s10` a git workspace (`git_branch` line); `s11` a `subagent` child (its two requests in
    between); `s13`–`s15` HTTP 400 and 404 (run ends), 429 (re-sent); every request's headers are fx's (`host`
    127.0.0.1:<forwarder>, `user-agent: fx/0.0.16`, …);
  - one byte changed in a recorded request (inside an earlier call's argument text): caught at that request;
    synthetic recordings: an abandoned call then re-sent, a broken stream then the re-send with fx's recovery prompt
    (both pass), an extra request after the last reply (reported);
  - **the board's own trial** (`regex-log__DPDvgA4`, GLM-5.3-Flash through the board's meter): the copy rebuilds its
    8 requests from fx's session log of that trial, and all 8 sizes equal the meter's (30,217 … 40,909 bytes).
- **No real recording yet:** recording run 1 is prepared (`runs/2026-11-27-fx-rec1/`).

## How it maps to Fausth 0.7

- **Prompt:** fx's base prompt (`src/builtins/system_prompt.md`, 6,249 characters), no host values.
- **Context messages:** six `session_start` hooks (`fx-web-search`, `fx-project-instructions`, `fx-mcp`,
  `fx-turn-context`, `fx-permissions`, `fx-language`) run `fx_context`, which fills the host values into `with.text`
  and answers `add_context`; `wire.split_system` takes the wrappers out of the rendered `system` and writes each text
  as a `system` message of its own (gaps 1, 2).
- **Tools:** the 14 in fx's order, descriptions and schemas byte for byte. Replay takes every result from the
  recording (shell's envelope has a measured `duration_ms` and a random handle).
- **Argument text:** `as_sent` (fx sends the streamed text back unchanged); a text that isn't a JSON object goes back
  as `{}`, as Fausth does; fx's repairs (`pre_check` `fx-args`, `shown: modified`) go back as fx writes them (gap 5).
- **Reasoning:** every earlier reply's provider fields as received (KIT: `reasoning_content`), kept by the host
  (`wire.Notes`) and checked against the engine's `reasoning` (gap 3).
- **Hooks:** `fx-reply` (`post_response`: the continuation `retry`), `fx-args` (`pre_check` on every tool: fx's
  repairs; `allow` otherwise).
- **Engine texts:** `unknown_tool: "Unsupported tool: {tool}"`, `invalid_arguments: "{reasons}"` (the tool's own
  answer, gap 4), `malformed_arguments: "{parse_error}"` (fx's failure JSON, from the host), `tool_error: "{error}"`.
- **Subagents:** `subagent` with `action: run` is bound by the runner to a run of `subagent-run.yaml` (§13.1) whose
  user message is the task; its answer is `{"ok":true,"result":<the child's last text>,"error_code":null}` (gap 11).
- **Run end:** `stop` after the final reply; a stream or status fx rejects is a `failure` no hook answers →
  `infra_failure` (fx exits 1 there too); fx's loop stops end the run from the host before the next request →
  `host_end` (gap 10).
- **Limits:** none in fx under Harbor (no step limit); the file sets 1,000,000.

## Gaps: where Fausth and fx part

| # | Gap | Where it stays | Status |
|---|---|---|---|
| 1 | **Seven `system` messages, never merged:** the prompt, the web-search guidance, the project-instructions guidance, the MCP list, the turn context, the permission note, the language rule, each its own message before the task. Fausth renders `session_start` context into one `system` text (§9.1). | wire (`split_system` by the `fx-*` wrappers), spec (SPEC-DIFF F1) | covered (all scenarios) |
| 2 | **Host values in hook texts:** the turn context's workspace root, cwd, `${OS} ${KERNEL_RELEASE}`, shell path, UTC date, home, and the git lines (`git_branch: <b>` only in a repository, `git_worktree: unknown\|dirty`, GitHub remote lines). §2.1 fills only the prompt and tool descriptions. | binding `fx_context`; spec (F2, joins Codex X2, Kimi K3, Qwen Q8, OpenClaw C2) | covered; replay reads the values from the recorded turn context (s10: the branch line) |
| 3 | **Provider reasoning fields replayed as received:** `reasoning`, `reasoning_content`, `reasoning_details`, each with its presence (a field seen only as `null` goes back as `null`), in that fixed order, and only while provider, model and call ids are the reply's. The engine logs one `reasoning`; the Chat Completions adapter names it `reasoning_content`. | wire (`Notes` per reply, checked against the engine's entry), spec (F3) | covered for KIT (`reasoning_content` only, every scenario); `reasoning_details` numbers would be re-written by Python, not kept as their source text (not on KIT) |
| 4 | **No schema check:** each tool decodes its own arguments (shell: action-field corrections; read_file: `Path not found: …`); an unknown tool gets `Unsupported tool: <name>`. Fausth checks the schema first. | `check_arguments: none` (0.7.3; before: host `reasons`), `texts`; joins "No schema check at all" (D1, M5, X4) | yes |
| 5 | **Argument repairs, shown repaired:** shell without `action` gets the one action its fields fit (inserted first), an exact `{"request": {…}}` is unwrapped (shell, subagent with run/message, read_tool_result); later requests show fx's compact rewrite. | `pre_check` `fx-args` with `shown: modified` and `args_text` (Fausth 0.7) by fx's rules (`tools.repair`) | covered (s02); a repaired call holding a float would differ (Zig writes doubles as `1.5e0`, Python `1.5`) |
| 6 | **Text fx appends to a tool result:** `<fx-context-update>` (cwd, date, permissions changed mid-turn), `<scoped-rules>` (an AGENTS.md a tool first reaches), the identical-failure suffix (`\n\nThis exact call has already failed <n> times this turn with the same arguments. Do not retry it unchanged.`). | replay: inside fx's recorded tool text; live: not built; spec (F4) | covered for tokens (s02: the suffix); the log credits the text to the tool |
| 7 | **Measured values in tool results:** shell's `duration_ms`, `full_output_handle`. | tools (replay: the recording) | covered in replay; none (tool output) |
| 8 | **Continuation after silent tool steps:** after ≥2 tool steps in a row without text, a reply without text (whitespace only) gets `Summarize what you just did.` as a plain user message, once per turn; the reply stays only when it carried provider state. | `post_response` `fx-reply`: `retry` with `wrap: false` and `keep_reply` (Fausth 0.7) | covered (s04) |
| 9 | **Retries and stream failures:** HTTP 429/5xx and abandoned calls are re-sent unchanged; other 4xx end the run; a stream fx's reducer rejects (no `[DONE]`, `length`, content filter, refusal, inconsistent finish) ends it (exit 1); a stream broken by the transport after output is re-sent once with a recovery prompt as an extra user message of that request only. Through Mouseion's proxy a broken upstream stream ends cleanly, so fx reads it as incomplete (s12). | host (identical re-sends; failures handed to the engine as `failure` → `infra_failure`; the recovery prompt in the wire only), spec (F6 for the request-only message, joins Qwen Q1) | covered (s03, s05–s07, s12–s15, synthetic) |
| 10 | **Loop stops after a batch:** three batches in a row whose calls all had arguments that weren't JSON objects; a shell call failing with the same stored arguments as a failed shell call of the previous batch; (a repeated shell validation correction). fx ends the turn after the batch, sending nothing. No Fausth event follows a batch (`post_tool` doesn't fire for malformed calls, and its `end` would stop the batch's later calls). | `pre_request` hook `fx-loop-stop`: `end` (0.7.3, F5; before: the host's `host_end`) | covered (s08, s09); the validation-correction stop is not built (replay "as far as recorded") |
| 11 | **Subagents:** `subagent` `run` is a child with the parent's first five context messages and 13 tools; `message` keeps named persistent children whose results arrive later as messages of their own (`continue_pending_subagent`); a child given `model` requests that id at the endpoint (KIT refuses it: the child's failure is fx's tool text). | §13.1 binding for `run`; joins Kimi K5 | `run` covered (s11); `message` not built; a refused child model is answered with fx's recorded text, against §13.1's failure rule |
| 12 | **Call ids:** portable ids (`[A-Za-z0-9_-]{1,64}`) are kept; when any isn't, each non-portable id of a reply without provider state becomes `fx_<first 20 bytes of sha256 in hex>_<n>`. | wire (`_projection`); joins "Call ids rewritten by the harness" | KIT's ids are portable; the rewrite is ported, not provoked (s02's non-portable id was kept: its reply had reasoning) |
| 13 | **Images:** image tool results come as an extra user message after the tool messages; user images as parts. | not built | not covered (a text task rarely reads an image) |
| 14 | **Compaction:** only with a known window (none under Harbor: no `model_metadata`) or after a provider overflow error; a checkpoint of exact user messages and final replies, model notes and record handles. | not built | not covered; a trial past KIT's 524,288-token window would differ there |
| 15 | **Wire details** (no spec concept): body `{"model","stream","stream_options","messages","tools"}`, `content: null` without text, empty replies skipped, no effort, `max_tokens` or `tool_choice`; headers `host`, `authorization`, `user-agent: fx/0.0.16`, `connection: close`, `content-length`, `content-type`, `accept: text/event-stream`. | wire | covered; custom |
| 16 | **Requests besides the loop:** none (no title, probe, model list; nothing after the last reply). | — | none needed (jail logs) |

## For the user

Nothing blocks the recording run. Choices made conservatively, with my recommendation:

1. **The forwarder is a static C binary** (`runs/2026-11-27-fx-rec1/mouseion-fwd.c`, 920 KB static, uploaded into
   each container), not a Python relay or `socat`: Terminal-Bench images needn't have Python, and installing `socat`
   would add a package the model could see. It relays raw TCP, so the proxy gets fx's bytes; the one value that differs
   from a direct connection is fx's own `host: 127.0.0.1:8788`. Recommended: keep.
2. **A `length` cut or a broken stream is an infrastructure failure in the log** (`failure`, no hook → `infra_failure`),
   because fx classes it as a provider error and exits 1. Alternative: a `post_response` `end` (`harness_end`), which
   would score it as the harness's decision. Recommended: keep (it is fx's own classification).
3. **fx's loop stops end the copy with `host_end`** (gap 10): Fausth has no event after a batch. SPEC-DIFF F5
   proposes `end` on `pre_request`.
4. **Version:** the board's 0.0.16 (the queue's); 0.0.18 is current (2026-11-25), not compared.
5. **`fx-args` runs on every tool** (a `pre_check` hook that answers `allow` for all but three): it marks each call
   for the host in order; the log has one `hook` entry per call more than needed.

## Research corrections (from the binary's own requests, 2026-11-26)

- Reasoning fields go back in a **fixed order** (`reasoning`, `reasoning_content`, `reasoning_details`), not in arrival
  order, and a field seen only as `null` is sent as `null` (`Reducer.reasoning_state`).
- A non-portable call id is **kept** when its reply carried provider state (`tool_call_ids.zig`: protected); only
  replies without it get `fx_<hex>_<n>`.
- Shell calls without `action` and calls wrapped in `{"request": …}` are **repaired and shown repaired** (compact,
  `action` first), not sent back as the model wrote them.
- `finish_reason: length`, a stream without `[DONE]`, HTTP 400 and 404 **end fx's run** (exit 1), with no retry and no
  empty-length retry (that needs a known window); HTTP 429 is re-sent after 0.25 s like a 5xx (the 60-s floor applies
  only past 15 minutes of recovery).
- Not in the research: the continuation after silent tool steps, the three loop stops, the identical-failure suffix,
  the `git_branch` line, the child's request shape (six system messages, 13 tools, the task as given).

## Not verified

- No real recording: KIT's answers through the forwarder, real shell results, `<fx-context-update>` and `<scoped-rules>`
  texts, a run across midnight UTC.
- The validation-correction loop stop, `subagent` `message`, images, compaction (gaps 10, 11, 13, 14).
- What a refused child model looks like end to end (the child's request is rebuilt; its error text comes from the
  recording).

## Fausth 0.7.2 (port, 2026-11-29)

The file declares `spec: harness/0.7.2`; `tools/verify.py` stays as expected for every recording.

Moved: F1 and F2. The six instruction-lane hooks (five in the subagent's file) are `core_context` hooks with `message: {role: system}`, `system` messages of their own; the `fx_context` binding and `split_system` are gone. The turn context's values are filled when the hook fires (`host_values()`) and its `git_branch` line is a line block on `GIT_BRANCH`; `GIT_CONTEXT` became `GIT_BRANCH` and `GIT_STATE` (the worktree and remote lines). `checks/build_yaml.py` writes the new spec value but still the 0.7.0 hook forms: re-apply this port's hook changes after regenerating the file.

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`), the
verdict lines and report, harness loading and hook decisions from `lib/py/mouseion_lib/`; fx's re-send rules (429/5xx
again, a broken stream again with its recovery prompt, other failures end the run) stay its own. 0.7.3 forms in the
files (`build_yaml.py` writes both): `check_arguments: none` (gap 4), so the host's `reasons()` and
`invalid_arguments: "{reasons}"` go; fx's loop stops after a batch are a `pre_request` hook `fx-loop-stop` answering
`end` (F5, gap 10) instead of the host's `host_end` (a stop where the recording ends is still a complete replay, as
before); each request fx sent again is an `attempt` entry. Not moved: F6's recovery prompt stays in the wire's re-send
(through the proxy such a stream ends cleanly; only a synthetic check meets it); `subagent` `message` (detached
children) is still not built. Fixed on the way, each in its own commit: `build_yaml.py` wrote the 0.6-era file again
since the 0.7.2 port (the static check's harness-file step failed); `board_check.py` still bound `fx_context` and gave
no host values (SIZES DIFFER); fx sends `{}` for a text that isn't a JSON object, which 0.7.3's `as_sent` keeps
(s02-errors failed). Runner 1,163 → 1,081 lines (`run.py`, `wire.py`, `tools.py`). Static check ALL OK; verify 11 of 11.

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`, `cli.model_id`), the host's
fixed part (`host.Host`), the replay's end (`replay.finish`) and the live post (`live.post`, fx's 10 tries on 408,
429, 5xx and no answer, retryDelayNs apart, as a `live.Retry`) from `lib/py/mouseion_lib/`.

0.7.4: fx's stop after three batches in a row whose calls all had malformed arguments
(max_consecutive_malformed_argument_batches) is now the file's end rule `fx-malformed-stop`: `core_end` on
`pre_request` with `when: {streak: steps, where: {malformed: true}, since: "@turn", min: 3}` (a reply without calls
is no step of the streak, as fx leaves its counter alone then); `tools.BatchRules` lost that counter. The other stop,
a failed shell call repeating one of the previous batch's, stays the binding `fx_loop_stop`: "failed" is read from
the shell output (`shell_failed`, not `ok`), and the repeat is any failed call of this batch against any of the
previous batch's by fx's digest of the stored arguments, not a streak of consecutive equal calls. The continuation
after silent tool steps stays `fx_reply` too: its count is of steps whose reply had calls but no text, which no
`where` can say.
