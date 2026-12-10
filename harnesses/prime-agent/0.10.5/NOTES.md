# Prime Agent 0.10.5 on Fausth 0.7.2: the rebuild

> **Licence and attribution.** This entry is derived from Prime Agent (Prime Intellect) 0.10.5 (MIT; Copyright (c) 2025-2026 Prime Intellect Ltd.; Copyright (c) 2025 Mario Zechner, used under the MIT License.). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Status (2026-11-30): static rebuild done, ALL OK offline; not yet recorded.** 12 scenarios of the shipped,
unpatched release binary (archive sha256 `b9f653f4…94f3b3`, executable `610d957b…2464da3`), run offline in the
network jail through a test instance of `proxy/recorder.py` in front of a scripted model, replay **token- and
byte-identical, headers checked as a set** (50 requests: agent turns, harness messages, the post-run compaction
summaries, the refine review and the /refine plan); a one-byte change and a header change are caught, a cut-off side
request and an extra keyless request are handled as Mouseion's other entries handle them. Round 5 of
`docs/plan-automation.md` §5; research in `research/prime-agent-versions/`; run files in
`runs/2026-11-27-prime-agent-rec1/`.

| File | What |
|---|---|
| `harness.yaml` | the prompt (32,198 chars, five host values), the one tool `python_repl`, Prime's texts, the digest as a context message, six hooks (arguments, harness messages, failed reply, wake, turn boundary); written by `checks/build_yaml.py` from the research's captured texts |
| `Cargo.toml`, `src/` | the bare runner in Rust on Fausth's Rust engine (`../../../../fausth/engines/rs`, tag v0.7.2): `main.rs` (replay, live), `wire.rs` (Prime's Chat Completions body, stream reader, headers), `host.rs` (the handlers, the tool pack), `boundary.rs` (the turn boundary: compaction, review, /refine), `partial_json.rs` and `validation.rs` (Prime's own argument parser and validator, copied), `replay.rs`, `live.rs` (never run), `json.rs` |
| `checks/` | `static_check.sh` (→ ALL OK), `capture.py`, `kit_stub.py`, `tamper.py`, `scenarios/` (12) |
| `SPEC-DIFF.md` | what Fausth would need (P1–P6), for the round 5 review |

Build: `cargo build --release -j 4` (in this folder). Replay a recording:
`target/release/prime-agent-rebuild replay <recording.jsonl> [--context-window 200000]`.

## What Prime Agent sends (and what it keeps from pi)

Prime Agent is pi **0.74.0** forked (May 2026), kept in TypeScript until 0.9.8 and ported to Rust since 0.9.9; 0.10.5 is
the Rust port. **Kept from pi, byte for byte where it reaches the wire** (compare `harnesses/pi/1.5.2/wire.ts`): pi-ai's
Chat Completions body and key order (`model, messages, stream, stream_options, store, max_completion_tokens, tools,
reasoning_effort`), `content: null` on a call-only turn, reasoning sent back under the field it streamed in, tool
results as `role: tool` in call order, provider call ids unchanged, user content as text parts, `Tool x not found`, pi's
validation wording (`Validation failed for tool "…":\n  - <path>: <msg>\n\nReceived arguments:\n<pretty JSON>`),
`model_order` argument text, pi's `models.json` schema, pi's "# Project Context" block for AGENTS.md, pi's compaction
design (cut at `keepRecentTokens` 20,000, split-turn prefix summary, `reserveTokens` 16,384), pi ≤ 1.2.0's repair of
malformed argument JSON (a partial parser), and "an empty reply ends the run". **Changed:** the system prompt is
`developer` (pi's recordings forced `system`); `"strict": false` on the tool; `max_completion_tokens` is the configured
16,384 without pi 1.5.x's clamp; a reasoning-only assistant turn stays in the history (pi drops it); lowercase headers
without a User-Agent, a fresh 32-hex request id twice (`idempotency-key`, `x-acp-model-request-id`) and the session id
(`x-pi-session-id`), the three in a different order in almost every request (a HashMap); values are coerced to the
schema's types before the check. **New:** a 32k-character prompt around one tool, `python_repl` (a Python kernel),
with the session id inside it; a `[harness-digest]` user message before the task; harness messages (`[bash-done …]`)
steered into the run or waking it after its last answer; compaction only at the turn boundary, after the run, followed
by the automatic /refine review and, if it approves, a /refine request; no provider retries in print mode.

## How it maps to Fausth

- **Prompt and host values:** `${INSTALL_DIR}` (the bundled skills' paths), `${UTC_DATE}` (Prime's "Current date" is
  UTC, so not the standard `DATE`), `${CWD}`, `${SESSION_DIR}`/`${SESSION_ID}` (the conversation log), and
  `${CONTEXT_FILES}` inside a paragraph block `${if CONTEXT_FILES}` for pi's AGENTS.md block. In replay all come from
  the first request (`main.rs from_first`); the context window, which no request carries, is `--context-window`
  (200,000: the wrapper's models.json).
- **Digest:** `session_start` `core_context` with `message: {role: user, group: digest}` (0.7.2): a user message of its
  own before the task (the group gives it `parts`, so hooks tell it from the task).
- **Arguments:** the `arguments` `pre_check` hook runs Prime's own parser and coercion (`partial_json.rs`,
  `validation.rs`, copied from the source): repaired text → `modify` with `shown: modified` (the repaired object goes
  back, `{"code": "print(1)"` → `{"code":"print(1)"}`); coerced values → `modify` with `shown: model` (`{"code":5}` stays
  in the history, `5` runs); the host's `reasons()` gives Prime's error lines.
- **Harness messages:** `pre_request` `add_context` with `wrap: false` (one per request: Prime's steering queue is
  one-at-a-time) and `stop` `continue` with `wrap: false` (the wake after the last answer).
- **Turn boundary:** the `stop` hook `turn-boundary` (and `post_response` `failed-reply` for a failed reply, which then
  ends the run): the host ports Prime's threshold, cut, serializer, summary requests (two at once when the history and
  a split turn's prefix are both summarized), shorter-summary retry, review and /refine (`boundary.rs`); nothing
  replaces the engine's context, since nothing follows.
- **Wire:** `wire.rs` writes the body from the neutral request (system as `developer`, reasoning field per answer).

## Gap table

| # | Where Fausth and Prime part | Where it stays | Covered? |
|---|---|---|---|
| 1 | Harness messages (`[bash-done pid:N exit:M]\n\nCommand: "<cmd>"`) arrive from the kernel, steered after a tool batch or waking the run after its last answer | `pre_request` `add_context` / `stop` `continue`, `wrap: false`; the text from the recording (replay) or the kernel (live: none, stubs) | yes in replay (s9, s10, s12); SPEC-DIFF P1 |
| 2 | Compaction only at the turn boundary, after the run, as side requests nothing reads; then review → /refine, the second fed by the first's verdict | host (`boundary.rs`) from `stop` and the failed-reply hook | yes (s6, s7, s12); SPEC-DIFF P2, P3 |
| 3 | The history and prefix summaries go out at once (`tokio::join!`), in either order | replay matches the pair by kind | yes |
| 4 | Repaired arguments that are also coerced: Prime sends back the repaired, uncoerced object; `shown: modified` shows the checked (coerced) one | `pre_check` | no (never seen; needs malformed JSON with a wrong type); SPEC-DIFF P4 |
| 5 | Prime's validator isn't JSON Schema's: `"timeout": 5.0` fails Prime's integer check (serde reads a double) but passes Fausth's; Prime coerces types first | `pre_check` coercion, host `reasons()`; the 5.0 case would run in the copy | partly; SPEC-DIFF P5 |
| 6 | Argument text numbers: Prime writes serde_json's floats (`1.0` stays `1.0`), `model_order` writes `1` | engine | no (not seen; integers and `2.5` are equal, s2) |
| 7 | Request ids in headers, per request, in random order | wire / replay (headers as a set; an id reused only for the same body) | yes |
| 8 | A provider overflow (HTTP 413, "context length" errors) → Prime compacts and re-issues the turn once | not built: the run ends (failed reply) and the replay reports Prime's later requests | no (needs KIT's 524k limit; not provoked offline) |
| 9 | Model-requested compaction (`compact()` in the REPL) and refinement (`await refine.run()`) at the turn boundary | not built: the replay reports the requests it didn't predict | no (not provoked) |
| 10 | A python result's error flag (the kernel's status) is invisible on the wire but labels it in the refine requests' conversation | replay reads the flags from the recorded refine requests (`[Tool result (python_repl, error) #n]`); without them, `false` | yes where it matters; SPEC-DIFF P6 |
| 11 | Subagents (`rlm.spawn`): child sessions with their own requests to the same endpoint | not built: requests with another `x-pi-session-id` are reported as a child's | no |
| 12 | The kernel's texts (durations, pids, cell counters, background output) | tool pack: from the recording (replay); stubs (live) | yes in replay |
| 13 | A turn the kernel ends (`terminate` from the REPL) without a new request | not built (the replay ends as far as recorded) | no (not provoked) |
| 14 | No step, call or wake limit | `limits` set to 100,000 | yes |
| 15 | Print mode makes no provider retry (auto_retry.rs is the daemon's); a failed reply ends the run after the turn boundary | `post_response` `end` | yes (s11) |
| 16 | Tool-call stream details: blocks by index or id, the first reasoning field, content deltas joined, `finish_reason` errors (`content_filter`, unknown) and a stream without a finish reason or `[DONE]` count as failed | `wire.rs parse_stream` | yes (stream rules ported; failures s11) |

## How to re-run the static check

```bash
cd <mouseion>
harnesses/prime-agent/0.10.5/checks/static_check.sh <prime-agent-0.10.5-linux-x64.tar.gz> <base home> <scratch dir>
```

The archive from the GitHub release v0.10.5 (sha256 checked); the base home is a home whose `~/.cache/uv` and
`~/.local/bin` (uv, python3.11) were filled once with what Prime's kernel bootstrap installs (2026-11-30:
`/tmp/claude-1000/-home-mark-research/958817a3-4258-45b3-922d-c75ff523702a/scratchpad/work/pa/basehome`, the research's;
a scratch path, so it may be gone: refill as `research/prime-agent-versions/README.md` "The Python kernel" says). Each
scenario runs `prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high` in the jail
(`tools/netjail/netjail.c`), with `DO_NOT_TRACK=1` and `UV_OFFLINE=1`; the kernel runs only the
scenario's code (prints, a file write in the scratch folder, `echo`, `sleep`). About 2 minutes. Result 2026-11-30:
**ALL OK** (`s1-basic` … `s12-history`, the telemetry comparison, the one-byte and header changes, the synthetic
recordings).

## For the user

1. **POST_EXIT_WAIT:** the brief expected Prime's post-run requests to race Harbor's teardown. The static check shows
   Prime makes them inside the process, before it exits (s6, s7, s12: summary, review, /refine recorded, then exit
   0), and it also waits for live background `bash()` commands. The wrapper's wait is condition-based anyway (until no
   `prime-agent` or kernel process is left, ≤ 120 s; it returns at once normally). Recommendation: keep it.
2. **A background command that never ends** (a server started with `bash()`) keeps Prime alive after its last answer
   until Harbor's agent timeout (as shipped); then the post-run requests never go out. Recommendation: as shipped.
3. **Window:** the wrapper's models.json says 200,000 (pi's recordings' value); Prime compacts only after the run, at
   167,232 tokens, and KIT accepts up to 524,288, so a long trial may end with a summary, a review and possibly a
   /refine request. A provider overflow (gap 8) would show as "Prime sent more" in the replay.
4. **Kernel install:** the wrapper runs the archive's own `install.sh --archive` (it pre-warms the kernel; offline in
   the jail the pre-warm failed, so the wrapper retries `prime-agent --prime-agent-bootstrap` and fails the setup if
   there's still no kernel venv). Watch the smoke's `agent/install.txt` for the kernel's packages.
5. **No `--session-dir`** (the research's harbor.md proposed one): the session path is in the prompt, so the default
   keeps the prompt as a default install sends it; the wrapper saves `~/.prime/agent/sessions` instead.

## On the runner library (Fausth 0.7.3, 2026-12-03)

Runner lines (`src/*.rs`) 2,910 → 2,727; `harness.yaml` 462 → 465. Moved to `lib/rs` (mouseion-lib): `src/json.rs`
(json), the flags (cli), harness loading (harness), recording reading and url paths (recording), the per-request
comparison (compare `Tally`: a request identical only as JSON, or with other headers than Prime's, still counts as a
problem, as before), the verdict lines (verdict `token`, `wire_coverage`) and the report file, the tool result in a
recorded request (chat `tool_result`). The checks' capture uses `capture.start/stop/keep`; `kit_stub.py` stays Prime's
(replies chosen by `match`).

0.7.3 forms the file uses now: `check_arguments: none` with a `pre_check` `reject` (P5): the `arguments` hook runs
Prime's own validator after coercing (`validation.rs` `validate_tool_arguments`, serde integers: `5.0` fails) and
rejects a call it refuses with Prime's whole message, so host `reasons()` and the `invalid_arguments` template are
gone. `reject` keeps the model's text in history, so a call whose text Prime's parser repaired and then refuses
(s2-quirks: `[1,2]` becomes `{}`, which lacks `code`: P4's "both at once", seen after all) is a `modify` (shown:
modified) and its binding answers with the validator's message as the call's error. Report lines:
per request the lib's (`turn 2 (seq 2): 1 differences`, `identical, same bytes, headers as Prime's`) in place of
`… NOT IDENTICAL`; `NOT TOKEN-IDENTICAL`, `NOT WIRE-IDENTICAL` in place of `NOT IDENTICAL`, `WIRE: not identical`
(the static check greps the new ones).
Static check ALL OK (shipped binary, jailed; one earlier run had s10-steer's original send a fourth request: the
background shell's notice timing, two reruns gave three); verify 11 of 11.

**Static check on a quiet machine (2026-12-04, decision 22).** Run it when the machine is quiet (`uptime`): s10-steer depends on when Prime's background shell's notice arrives; the check now runs s10-steer's whole check (scenario, three requests, the steered notice) once more before its failure counts. Everything else stays as strict.

## Library phase 2 and Fausth 0.7.4 (2026-12-07)

The user's decision 24. From the library: `live::request` (the HTTP exchange; `live.rs` keeps Prime's headers, the
id-header order and `accept-encoding: identity`), `live::tool_stub`, `cli::{main, task, key, harness_path, write_log,
shell, live_end}`, `replay::{headers, result_text}`. `replay::Streams` doesn't fit: Prime's requests are one stream
matched in recorded order, with the two summary requests that race on the wire matched by kind among the next two, and
the out-of-order count and the idempotency-key check read that one stream; per-kind streams would change what the
report counts. No `with_attempts`: print mode doesn't retry (`MAX_RETRIES` 0; clippy's always-true comparison is
allowed on `exchange`, so the policy still reads as the daemon's). The 0.7.4 forms fit only partly, so the turn
boundary stays code (`pa_boundary`): its compaction never changes the engine's conversation (a print run exits, so
history and prefix summaries, the /refine review and /refine are side requests; no `cut` or `replace_context`), it
runs from two hooks (`stop`, and `post_response` after a failed reply, whose usage doesn't count), and its threshold,
min(max(0.95 W, keepRecent + 2 reserve + 1), W − maxTokens − max(reserve, 4096)), depends on `max_tokens` as well
as the window, so a `when` with `{window: f}` can't hold it, and an absolute `min` would fix the window the replay
reads from `--context-window`. The report's per-run notes ("context N tokens, threshold T: no compaction") come from
the same code. Runner 2,727 → 2,647 lines (`src/*.rs`); the file unchanged (465).
