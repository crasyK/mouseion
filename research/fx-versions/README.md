# fx 0.0.16: the model-facing layer

Phase 1 of Mouseion's round-3 entry (`docs/briefs/new-entry.md`), done 2026-11-26 from the tag's source and the
released binary, offline. Scope: what fx sends to the model endpoint (and anywhere else) in a headless single-task run
as Harbor 0.27.0 starts it (`fx ask --yolo --json -- <task>`), Terminal-Bench, an OpenAI-compatible Chat Completions
endpoint. No fx agent loop ran against any endpoint, no model was called, no tool ran: the binary ran in a network jail
against a local stub that records requests and never returns a completion. The runner will be Python (the user's
decision, `plan-automation.md` §4.7), so `request-assembly.md` §6 documents the exact bytes fx's Zig writer produces.

## Sources

**Canonical repo:** https://github.com/vercel-labs/fx (Zig 0.17, `build.zig`). Tags `v0.0.2` … `v0.0.18` (and older
`v0.3.x`/`v0.4.x` from August, a different numbering).

| Item | Identity |
|---|---|
| Tag `v0.0.16` | lightweight tag → commit `481104fdbc247aab4e987e875402dc735e82642e` (2026-10-29 15:54 −0400); `CHANGELOG.md` §0.0.16 |
| GitHub release v0.0.16 | published 2026-10-29 21:29 UTC; notes: "fx uses 41% fewer tokens …" (prompt-caching and context-update changes, `fx ask --json` cache counts, invalid-UTF-8 fixes) |
| Binary | `fx-linux-x86_64.tar.gz` (5,680,318 bytes, sha256 `f0fb822c7be546c80bcc89d50521bc1454435e0c6f586e8420c4e2b84fa80599`, equal to the release's `.sha256` asset and to `https://releases.fx.sh/v0.0.16/fx-linux-x86_64.tar.gz`); `fx` 12,814,000 bytes, static, stripped; `fx --version` → `0.0.16`, `fx status` → `build_revision: 481104fdbc24` (the tag commit) |
| Installer | `https://fx.sh/setup.sh` as fetched 2026-11-26, sha256 `254c2d4410678aa28acb17941f5447b34b312f829893d4261bb4d713508f924f`: downloads `https://releases.fx.sh/<version>/fx-<os>-<arch>.tar.gz`, no checksum check, installs `~/.local/bin/fx` |
| Harbor | `harbor==0.27.0`, `harbor/agents/installed/fx.py` (+ `fx_dev.py`, the dev channel) |
| The board | fx 0.0.16 is the Harness Leaderboard's version; its `HFFx` (provider `hlb`, `context_window`) — `harbor.md` §4 |
| Ground truth | board trial `20261108-063145-glm-5-3-flash-full-low-74a5/…/regex-log__DPDvgA4` (GLM-5.3-Flash, effort low): fx's own session (`fx-sessions/v2/<id>/log.jsonl`, blobs), `fx.json`, `hlb-meter.jsonl` (8 requests), `hlb-record.jsonl`. Raw board data is not republished here |

Newer: 0.0.17 (2026-11-14), 0.0.18 (2026-11-25). This entry pins the board's 0.0.16; not compared.

## Licence

Apache-2.0 (`LICENSE`; appendix line `Copyright 2025 Vercel, Inc.`), third-party material in `THIRD_PARTY_NOTICES.md`
(interface sounds from cuelume, MIT). Prompt, tool and error texts in this folder are Vercel's; keep this notice:

```text
Copyright 2025 Vercel, Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

## Method (offline)

The same jail as Grok Build (`drivers/netjail.c`: seccomp user notification, loopback only, DNS refused and logged),
the recording stub (`drivers/stub.py`, never replies to a model request) and `drivers/capture.py`, with Harbor's env
(`FX_MODEL`, `FX_PROVIDER=runtime`, `FX_AUTO_UPGRADE=0`, `FX_SOUND=0`, key in `AI_GATEWAY_API_KEY`) and Harbor's
`~/.fx/settings.json` (captured with `drivers/harbor_cmd.py`). Every jail log was empty: no outbound attempt.

Later requests: fx resumes a saved session (`fx ask --resume-id <id>`). With the board trial's session copied into a
scratch `~/.fx/sessions/v2/` and the board's provider definition recovered from the binding hash stored in the session
(`sha256("fx-configured-provider-v1" ‖ len‖"hlb" ‖ len‖"openai-chat-completions" ‖
len‖"http://127.0.0.1:8787/reasoning-content/v1" ‖ len‖"bearer" ‖ len‖"HLB_FX_API_KEY")`, 8-byte big-endian
lengths; the stub listened on 8787), the 0.0.16 binary serialised the board's whole history itself.

Two traps: fx silently ignores `~/.fx/settings.json` when `~/.fx` is group- or world-writable (then
`UnknownConfiguredProvider`; Harbor's root umask 022 is fine), and a session folder without its `lock` file is
`InvalidSessionFormat`.

## Verification against the board

| Item | Check | Result |
|---|---|---|
| Request 1 | Harbor's config, the task, then host values swapped for the board's (`/app`, `/root`, its kernel and date, its model name) | 30,215 + 2 for the instruction's trailing `\n` (my shell capture dropped it) = **30,217 = meter** |
| Requests 1–8 | the board session resumed through the binary, history cut after each step | **30,217 / 33,675 / 35,233 / 35,954 / 36,830 / 38,510 / 39,456 / 40,909 = meter, 8 of 8** |
| Messages, tools | resumed request vs our fresh capture | the six generated system messages and 14 tools identical; only the `<fx-turn-context>` values differ |
| Python can write it | `json.dumps(body, ensure_ascii=False, separators=(",", ":"))` on the parsed 44 KB resumed body | **byte-identical** to fx's bytes (`request-assembly.md` §6) |
| Escaping | a task with every C0 control, DEL, `/`, `"`, `\`, non-ASCII, U+2028/2029, U+0085, BOM | exact rules in §6 |

## Files

| File | What |
|---|---|
| `system-prompt-0.0.16.txt` | the first system message (6,249 chars, no host values) |
| `first-messages-0.0.16.txt` | system messages 2–7 and the user message, placeholders `${CWD}`, `${HOME}`, `${KERNEL_RELEASE}`, `${DATE_UTC}`, `${TASK}` |
| `prompt-assembly.md` | the eight first messages, where each comes from, host values, context updates |
| `tools-0.0.16.json` | the `tools` array as sent: 14 tools, fx's order, 19,757 bytes compact |
| `request-assembly.md`, `example-request-0.0.16.json` | body keys and order, no effort, `max_tokens` rules, message shapes, reasoning replay, ids, arguments; **§6 the exact JSON bytes** for the Python wire module; first request and a constructed second turn |
| `tool-results.md` | result texts (shell's JSON envelope with `duration_ms`), caps, errors |
| `side-calls.md` | none besides subagents and compaction; no probe, no title call |
| `compaction.md` | trigger (80%, needs a known window), the compactor, the history afterwards |
| `memory.md` | none between runs; what persists |
| `harbor.md` | install, settings, run, what our wrapper must change (the plain-http proxy is refused) |
| `drivers/` | `netjail.c`, `stub.py`, `capture.py`, `harbor_cmd.py` |

## What fx sends (short)

One streamed Chat Completions request per step and nothing else: no probe, no title, no model list, nothing after the
last reply. Body, written by hand: `{"model","stream":true,"stream_options":{"include_usage":true},"messages",
"tools"}` (`tool_choice`, `parallel_tool_calls`, `max_tokens` only in cases that Harbor's setup never reaches). **No
`reasoning_effort`, ever,** on a configured provider. Messages: seven `system` messages (base prompt; the web-search
guidance; project-instructions guidance with "project-rules-omitted"; the MCP list; the turn context with cwd, kernel,
shell, UTC date, home, git; the permission note; a language rule), then the task verbatim as `user`. 14 tools (20 KB).
History append-only: assistant `content` (`null` without text), the provider's reasoning fields as received
(`reasoning_content` on KIT), `tool_calls` with the model's argument text; `tool` messages with the tool's text (shell:
a JSON envelope including the measured `duration_ms`).

## Rebuild notes (for phase 2)

**What will be hard:**

1. **The bytes are hand-written by a Zig program.** Key order is fixed by the writer, not by any JSON library; strings
   go through Zig's `std.json.Stringify`. The good news (§6): for valid UTF-8, Python's
   `json.dumps(obj, ensure_ascii=False, separators=(",", ":"))` on dicts built in fx's key order gives the same bytes;
   numbers are integers only (`max_tokens`, schema bounds). The wire module needs fx's key orders, not a JSON
   re-implementation.
2. **Seven system messages, never merged**, one of which (the turn context) carries host values including the kernel
   release (`Linux 6.12.113-…amzn2023…` on the board; the WSL kernel on our PC). Fausth merges consecutive
   contributions of one role; fx needs them separate.
3. **Reasoning replay as received:** every stored field among `reasoning`, `reasoning_content`, `reasoning_details`
   goes back under its own name, in arrival order, and only while provider and model match the reply's (and its call
   ids match); otherwise it is dropped silently.
4. **Measured time in tool results:** shell's envelope has `duration_ms` (like Kimi's wall time): replay must take it
   from the recording.
5. **Context updates instead of a fresh prompt:** when cwd, date, permissions etc. change, fx appends an
   `<fx-context-update>` block to the end of the next user message or tool result; history before it stays byte-stable
   (the 0.0.16 caching change). Single-task Terminal-Bench runs rarely change these; a long run across midnight UTC
   changes `date_utc`.
6. **Compaction only with a known window:** with Harbor's settings (no `model_metadata`) the window is unknown and
   auto-compaction is off; only provider-overflow recovery compacts. The compactor itself (turn and call handles, a
   linted ledger, lowest-effort model call with a fallback model) is the most complex part (`compaction.md`).
7. Tool-call ids that are not `[A-Za-z0-9_-]{1,64}` are rewritten to `fx_<sha256(id)[:40 hex]>_<n>` on the wire; KIT's
   ids pass unchanged.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How fx adds to it |
|---|---|
| Argument text as the model sent it (mini M3) | fx sends the streamed text unchanged; text that is not JSON is stored and resent as `{}` (`session_json.zig`), as Grok Build. Fourth harness with verbatim arguments |
| Call ids rewritten by the harness (Hermes D5) | non-portable ids → `fx_<hex>_<n>`; portable ids unchanged |
| Host values in the prompt (pi gap 6, Hermes D6, mini M4) | the turn-context block: workspace, cwd, `Linux <kernel>`, shell, UTC date, home, git worktree |
| Compaction shapes beyond "one user message + newest n" (pi gap 7, Hermes D4) | a sixth shape: a checkpoint with exact user messages and final replies plus model notes and record handles (M/T/L) |
| A hook on the reply before its calls run (pi `afterAnswer`, Hermes D3, mini M1) | a reply cut at `length` before any text is re-sent with a larger `max_tokens` when the window is known ("The reply ran out of output tokens before any text. Retrying with a higher limit."; `orchestrator.zig`) |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | fx | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **Several system messages in a row, not merged** | seven `system` messages before the task | host wire splits the rendered prompt into its parts | `system` as a list of separately sent parts in the harness file (or an `add_context` option `separate: true`, with Kimi's user-message case) |
| **Reasoning fields replayed as received, gated on provider and model** | `reasoning`, `reasoning_content`, `reasoning_details` back under their own names, only for the same provider+model | host wire from the recording | the Chat Completions `reasoning_key: as_received` proposed for Kimi, plus "drop when the model changed" |
| **Tool results with measured time** | shell `duration_ms` | tool stubs return the recorded text | none (tool output); note at the tool's declaration (with Kimi's row) |
| **Context updates appended to the next message** | `<fx-context-update>` after the user message or tool result where a change was noticed | host appends it | a hook that appends text to a tool result or user message (`post_tool` `modify` with append) — a small spec point if a second harness does it |
| **JSON written by hand in fixed key orders** | the whole body | Python `json.dumps` with dicts in fx's order (§6) | none (wire module) |

## For the user

- **The proxy URL is refused.** fx 0.0.16 rejects a plain-`http` base URL unless the host is `127.0.0.1`, `[::1]` or
  `localhost` (`InsecureBaseUrl`; `configured_provider.zig` `validate_url`). Our recorder is
  `http://192.0.2.1:8788/r/<trial>/v1`. Options: (a) a forwarder inside the trial container on
  `127.0.0.1:8788` to the proxy (e.g. `socat`, or a 20-line Python relay started by the wrapper before `fx ask`),
  base URL `http://127.0.0.1:8788/r/<trial>/v1`; (b) give the recorder an https endpoint with a certificate the
  container trusts; (c) the board's way (a meter inside the sandbox). **Recommendation: (a)**: the request bytes stay
  the same (the base URL is not in the body; only the `host` header changes). The board ran fx against
  `http://127.0.0.1:8787/reasoning-content/v1` for the same reason.
- **Effort cannot be set.** fx sends no `reasoning_effort` on a configured provider whatever `effort` says (source:
  the writer has no such key; board: "fx sends no effort at all"; offline: settings `effort: high` → none sent). The
  board's meter raised every request to the run's effort. Options: (a) run without effort (KIT's default) as shipped;
  (b) let the recorder add `reasoning_effort: high` after recording the harness's own bytes (the board's way; replay
  unaffected, but the run is then not "as shipped" on the wire to KIT). **Conservative: (a)**; (b) if you want effort
  high in every harness's recordings.
- **Window:** as shipped fx does not know KIT's window and never auto-compacts. Setting `model_metadata`
  (`context_window`, `max_output_tokens`) in the provider definition turns on compaction at 80% and a `max_tokens`.
  Conservative: as shipped.
- Version: 0.0.16 is the board's; 0.0.18 is current. Not compared.

## Not verified

- No live run: the bytes are the binary's, but replies, tool runs, result texts and compaction were never exercised
  offline.
- The live path vs the resume path: equal on the board trial's 8 requests; a multi-turn run adds a "Session file
  evidence" user message on resume that a live single-turn run never sends.
- Tool-result formats beyond the shell envelope and the write/edit one-liners; the compactor's request bytes.
- Subagent requests (`subagent` tool) and their prompts.
- What `web_fetch` sends (it fetches URLs itself, not through the model endpoint).
