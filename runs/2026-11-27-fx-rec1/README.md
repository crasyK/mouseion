# fx 0.0.16, recording run 1 (prepared 2026-11-26 night, not run)

**Goal:** the first recordings of the original fx 0.0.16, to replay through the rebuild
(`harnesses/fx/0.0.16/run.py replay`) for two verdicts: token-identical (main and subagent requests) and
wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`, `new-entry.md`): the same 10 tasks and model
as the round 1 runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 6 and 11
(`docs/overnight-2026-11-26.md`, `plan-automation.md` §4): fx through a forwarder on 127.0.0.1:8788 inside the trial
container, bodies unchanged; **fx without effort** (its writer has no field; the proxy never adds one); windows and
limits as shipped; everything pinned. Open for the user: `harnesses/fx/0.0.16/NOTES.md`, "For the user" (nothing
blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | fx `0.0.16` (the release binary `fx-linux-x86_64.tar.gz`, sha256 `f0fb822c…0599`; `fx` sha256 `b8670dcc…6cae`, checked after install) via Harbor 0.27.0's `Fx` adapter (agent `fx`, the board's; not `fx-dev`), wrapper `mouseion_fx.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/fx-rec1/`) |
| Wrapper changes | the settings' base URL `http://127.0.0.1:8788/r/<trial>/v1` and `mouseion-fwd` started before `fx ask` (stopped after, fx's exit status kept); the trial id in that URL; the binary's sha256 checked after Harbor's install; after the run `fx --version`, `fx status --json`, both sha256s and `uname -r` → `agent/install.txt`, `$HOME/.fx` → `agent/home.tgz` |
| Forwarder | `mouseion-fwd` (source `mouseion-fwd.c`, static x86-64, sha256 `3e12a338…fe3c`, a fresh `gcc -O2 -static` + `strip` here gives the same bytes): raw TCP 127.0.0.1:8788 → 192.0.2.1:8788, uploaded to `/opt/mouseion/`, checked by sha256 before and after the upload; log `agent/mouseion-fwd.log` (byte counts per connection, no content). The proxy sees the bytes fx wrote; the one value that differs from a direct connection is fx's own `host: 127.0.0.1:8788` header |
| Command (Harbor's) | `fx ask --yolo --json -- '<task>' < /dev/null \| stdbuf -oL tee /logs/agent/fx.json` (the task single-quoted, verbatim, trailing newline kept) |
| Environment (Harbor's) | `AI_GATEWAY_API_KEY` = the proxy key, `FX_AUTO_UPGRADE=0`, `FX_MODEL=kit.glm-5.3-flash`, `FX_PROVIDER=runtime`, `FX_SOUND=0`; `~/.fx/settings.json` = one provider `runtime` (`openai-chat-completions`, bearer from `AI_GATEWAY_API_KEY`), no `effort`, no `model_metadata` |
| Model | `kit.glm-5.3-flash` through the recording proxy (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`, `--base-url http://192.0.2.1:8788/r/__TRIAL__/v1`) |
| Effort | none (fx sends no `reasoning_effort` on a configured Chat Completions provider; KIT's default) |
| Window, limits | as shipped: no window known to fx, so no auto-compaction and no `max_tokens`; no step limit (`FX_MAX_AGENT_STEPS` unset) |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the round 1 and 2 runs (Chat Completions passes through unchanged) |

`check_wrapper.py` (a scratch venv with `harbor==0.27.0`, `PYTHONPATH=` this folder) runs the wrapper against a fake
environment (nothing executed, sockets blocked) and checks the settings file, the uploads and checks, the run command
and its environment, the install record: 8 of 8 ok on 2026-11-26.

**Expected in each recording** (from the static rebuild and its offline check against the binary,
`harnesses/fx/0.0.16/checks/`):
- main requests: `{"model":"kit.glm-5.3-flash","stream":true,"stream_options":{"include_usage":true},"messages":[…],
  "tools":[…]}` (no effort, no `max_tokens`, no `tool_choice`), seven `system` messages (the prompt; web-search
  guidance; project instructions with `<project-rules-omitted … reason="workspace is not below home" />`; the MCP
  list; the turn context with `/app`, the container's kernel, `/bin/bash`, the UTC date, `/root`, git lines; the
  `--yolo` permission note; the language rule), then the task verbatim, 14 tools; earlier replies with `content: null`
  when they had no text and KIT's `reasoning_content` as received; earlier calls' arguments as KIT wrote them (spaced);
  shell results as fx's JSON envelope with a measured `duration_ms`;
- an identical re-send after an HTTP 429/5xx; the run ends at a 4xx or a stream fx's reducer rejects (incomplete,
  `finish_reason: length`);
- `Summarize what you just did.` as a user message after two or more tool steps without text and a final reply
  without text (once per run);
- child requests (6 system messages, 13 tools, the task as the user message) when the model calls `subagent` with
  `action: run` (board: 2.9% of trials); a child given another `model` names it in its requests (KIT will refuse it);
- nothing after the last reply; no title, no probe, no model list.

**The rebuild doesn't cover yet** (NOTES.md gaps 6, 9, 11, 13): `<fx-context-update>` blocks (covered for tokens through
the recorded tool text), `subagent` with `action: message`, images, a stream recovery that isn't a plain re-send. A
recording with one of these shows NOT IDENTICAL at that request; the report names it.

## The run

`record-fx.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Copy this folder to `~/mouseion/fx-rec1/` on the PC first (with `mouseion-fwd`; the script
checks its sha256). Smoke first:

```bash
ONLY="fix-git" JOB=fx-0.0.16-smoke ./record-fx.sh
```

It should confirm: the install (`install.txt`: `0.0.16`, `build_revision` `481104fdbc24`, both sha256s), the
forwarder (`mouseion-fwd.log`: one line per request), the proxy URL with the trial name, no `reasoning_effort` in
the first request, and a clean replay (`.venv/bin/python harnesses/fx/0.0.16/run.py replay recordings/<trial>.jsonl`).
Then the 10 tasks:

```bash
./record-fx.sh
```

## Results (written 2026-11-29)

Recorded on recording-pc in the night of 2026-11-26/27 by the recording chain: smoke `fix-git__FKhQotF` (reward 1), then `fx-0.0.16-rec1`. **Rewards 10/10.** **All 11 recordings replay token-, byte- and wire-identical** (the 10 tasks: 77 requests); `manifest.json` added; `tools/verify.py` (2026-11-29): 117 of 117 as expected.

| Trial | Reward | Requests |
|---|---|---|
| cobol-modernization__rnJ8LRD | 1 | 18 |
| constraints-scheduling__ghRNKFT | 1 | 3 |
| fix-git__i3RLRiM | 1 | 8 |
| log-summary-date-ranges__cBNq79Q | 1 | 5 |
| nginx-request-logging__jMb2vbw | 1 | 8 |
| openssl-selfsigned-cert__Mwt8GPA | 1 | 6 |
| overfull-hbox__qeTcgQx | 1 | 12 |
| polyglot-c-py__QzJsmxo | 1 | 7 |
| regex-log__fLmbxyp | 1 | 5 |
| sqlite-db-truncate__KMGNqzt | 1 | 5 |
