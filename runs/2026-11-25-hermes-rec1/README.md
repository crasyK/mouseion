# Hermes Agent 0.22.6, recording run 1 (2026-11-25)

**Goal:** the first recordings of the original Hermes 0.22.6, to replay through the rebuild
(`harnesses/hermes/0.22.6/run.py replay`) for two verdicts: token-identical (model requests) and wire-identical
(every request, probes and the title call included). Not a scored study: rewards are noted, nothing is compared.

**The user's decisions** (`docs/plan-hermes.md`): version 0.22.6; the same 10 tasks, model and effort as pi's run 1;
probes and title calls are part of the wire. Run today (the user, 2026-11-25: "complete them all by the end of today").

## Setup

| Item | Value |
|---|---|
| Harness | Hermes Agent `v0.22.6` via Harbor 0.27.0's `Hermes` adapter, wrapper `mouseion_hermes.py` (here; on the PC in `~/mouseion/hermes-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name); `--reasoning high`; waits 20 s after Hermes exits so the title request (sent by the gateway daemon after the last reply) is not cut off; saves `/tmp/hermes` as `hermes-home.tgz` and the installed commit as `hermes-install.txt` in the trial's `agent/` folder |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`--api-format openai_chat_completions` → Hermes provider `custom:runtime`) |
| Thinking | `high` |
| Config | Harbor's as shipped (memory off, no context length, no max tokens; `research/hermes-versions/harbor.md` §3) |
| Tasks | pi run 1's 10 Terminal-Bench 2.1 tasks: `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Proxy | since 2026-11-25 records probes outside `/v1` (answered 404 by the proxy, as the board's proxy did) and, since that evening, requests without a key or with a wrong one (answered 401, not forwarded): Hermes sends its first server-type probes keyless (the rebuild's finding from the smoke recording; `proxy/README.md`) |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`): KIT was slow on the afternoon of the smoke runs; timeouts don't change the bytes |

**Known not pinned:** Harbor's installer script is fetched from Hermes's `main` branch at trial time
(`harbor.md` §1); the Hermes checkout itself is pinned to the tag. `hermes-install.txt` records what was installed.

## The run

`record-hermes.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit.

1. **Smoke runs** `hermes-0.22.6-smoke` (fix-git only), 2026-11-25 afternoon:
   - **1st (16:22 Berlin), failed in install:** Harbor's install ends with `hermes version`, which 0.22.6 doesn't
     have. Wrapper: `hermes --version`. (Job kept as `hermes-0.22.6-smoke-failed1`.)
   - **2nd (16:31), failed in install:** "no dependency environment is committed for this install; run `hermes pm
     repair`". Wrapper: `hermes pm repair && hermes --version`, as the board's adapter does. (`-failed2`.)
   - **3rd (16:46), installed and ran** (`hermes-install.txt`: v0.22.6, `f0d94882`), recording
     `recordings/fix-git__jao5azS.jsonl`: 16 requests (/v1/models ×5 and `POST /api/show` ×4 answered 404 by the proxy
     before the first chat call; then the probe waterfall `/api/v1/models`, `/api/tags`, `/v1/props`, `/version`,
     `/v1/models` and a second chat call), `reasoning_effort: high`, 19 tools, streamed. **But KIT was overloaded:**
     the first chat call waited 701 s for its first byte, the second 215 s, so Harbor's 900 s agent timeout ended the
     trial after 2 model calls (reward 0, no title call). Hermes and its tool were fast (the `git status` call took
     0.22 s). A tiny request at 17:20 Berlin still took 205 s to its first byte, against a median of about 1 s in the
     morning's recordings. The 10-task run waits for KIT to be fast again.

2. **The run** `hermes-0.22.6-rec1` (10 tasks), started 2026-11-25 20:16 Berlin (WSL clock 20:10) after the user's
   go ("may run overnight"). KIT before the start: first byte 1.3 s at 19:31, 19.6 s at 20:08. The first start
   didn't happen: the PC went back to sleep (about 5 minutes idle after a wake) while the SSH approval was pending,
   so the wait loop now wakes it every 3 minutes until SSH is approved. The first recordings open with the keyless
   vision waterfall (`/api/v1/models`, `/api/tags`, `/v1/props`, `/props`, `/version`, each 401 `auth: missing`, not
   forwarded), confirming the rebuild's inference from the smoke recording.

## Results

The run finished at 20:40 Berlin (25 minutes, 4 at a time). Rewards 8 of 10 (nginx-request-logging and
overfull-hbox failed; not a study, nothing compared). Every trial sent a title request.

**All 10 recordings replay through the rebuild TOKEN-IDENTICAL, every chat request byte-identical (98: 88 main, 10
title), and WIRE-IDENTICAL over all 265 requests** (5 fully, 5 as far as recorded: those trials were torn down before
Hermes priced the title's answer, so its last `/models` lookup never went out). Verified by me on 2026-11-25 evening;
reports and logs in `replay/`, the trials' Hermes logs, session files and rewards in `trials/` (no keys in them).

| Trial | Reward | Requests | Main | Title | Tokens | Wire |
|---|---|---|---|---|---|---|
| cobol-modernization | 1 | 43 | 22 | 1 | identical | identical |
| constraints-scheduling | 1 | 22 | 5 | 1 | identical | identical as far as recorded |
| fix-git | 1 | 27 | 7 | 1 | identical | identical as far as recorded |
| log-summary-date-ranges | 1 | 21 | 5 | 1 | identical | identical |
| nginx-request-logging | 0 | 22 | 7 | 1 | identical | identical as far as recorded |
| openssl-selfsigned-cert | 1 | 26 | 11 | 1 | identical | identical as far as recorded |
| overfull-hbox | 0 | 34 | 13 | 1 | identical | identical |
| polyglot-c-py | 1 | 23 | 7 | 1 | identical | identical |
| regex-log | 1 | 26 | 5 | 1 | identical | identical |
| sqlite-db-truncate | 1 | 21 | 6 | 1 | identical | identical as far as recorded |

**What the first replays found, and what changed in the rebuild** (`harnesses/hermes/0.22.6/NOTES.md`):

1. **Call ids (6 trials):** Hermes rewrites a parallel batch of KIT's `chatcmpl-tool-…` ids to `call_<sha256[:12]>`
   (`normalize_provider_tool_call_ids`) and renames reused ids `<id>_d<n>`. Ported to the host (gap 2).
2. **A tool call Hermes's stream reader loses (cobol, polyglot):** a text chunk starting with `:` is held back as a
   possible SSE comment and the rest of that chunk, the call's id and name included, is skipped. The call is then
   unknown (blank name), and Hermes prunes it and its result before the next request. Ported (gap 12, SPEC-DIFF D8).
   The same quirk would have lost 37 calls in pi's recordings, whose own reader handles them.
3. **Probe answers:** the replay now answers a probe path's n-th request with the n-th recorded answer (the warm-up's
   keyless waterfall gets 401s, later ones KIT's answers).
4. **After the title:** one keyless `/v1/models` 0.1 s after the title's answer (its pricing), not the export process,
   which sends nothing.
5. **A fifth context-length lookup when the task contains `@`** (constraints: an e-mail address): Hermes's inbound
   reference check. Ported.

**For the next run:** the wrapper's 20-s wait after Hermes exits was too short for KIT this evening (title answers
took up to 85 s). Wait for the title's answer instead (e.g. poll Hermes's session for a title, up to a few minutes).
