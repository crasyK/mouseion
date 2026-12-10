# pi 1.5.2, recording run 1 (planned 2026-11-25, 07:00 Berlin = 06:00 UTC)

**Goal:** the first recordings of the original pi 1.5.2, to replay through the rebuild
(`harnesses/pi/1.5.2/run.ts replay`) for the first real token-identity result. Not a scored study: rewards are
noted, nothing is compared.

**The user's decisions:** run on the gaming PC tomorrow at 7:00 (2026-11-24). Model, tasks and settings below are the
homeserver agent's proposal from that evening.

## Setup

| Item | Value |
|---|---|
| Harness | pi 1.5.2 via Harbor 0.27.0, wrapper `~/mouseion/harbor_ext/mouseion_pi.py` (adds `compat.supportsDeveloperRole: false`, one recording id per trial, install record) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1` |
| Thinking | `high` (KIT accepts low and high; pi sends `reasoning_effort: high`) |
| Limits in pi's models.json | contextWindow 200000, maxTokens 16384 (pi's history summary stays off) |
| Tasks | 10 from Terminal-Bench 2.1 (commit d49e28f), all passed the oracle on the rig: `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Why these | short, mixed categories, between them they use all four tools (file reads and edits in overfull-hbox, nginx-request-logging, cobol-modernization; shell work in fix-git, sqlite-db-truncate, openssl-selfsigned-cert) |
| Attempts | 1 per task |
| Concurrency | 4 |

## Before the run

1. **Network fix on the PC: done 2026-11-24 evening** (the PC agent; checked from the homeserver: 1200-byte pings pass,
   a 20 KB SSH output and a 400 KB upload from a PC container arrive whole). Was: packets over about 1150 bytes from `recording-pc` to the homeserver are
   dropped (2026-11-24: pings with 1150 bytes pass, 1200 fail; SSH output over 1.1 KB hangs). WSL's `eth0` has MTU
   1280 (inherited from Windows' Tailscale adapter), and the Tailscale node inside WSL also uses 1280, so its
   encrypted packets don't fit. Fix in WSL, with sudo:
   `printf '[Service]\nEnvironment=TS_DEBUG_MTU=1200\n' | sudo tee /etc/systemd/system/tailscaled.service.d/mtu.conf`
   (after `sudo mkdir -p` of that folder), then `sudo systemctl daemon-reload && sudo systemctl restart tailscaled`.
   Check from the homeserver: `ping -M do -s 1172 192.0.2.3` passes and a 5 KB SSH output arrives.
2. **Proxy key on the PC: done 2026-11-24** (the user's go-ahead): `~/.config/mouseion/proxy-key`, mode 600; a PC
   container got HTTP 200 from the proxy with it.
3. **SSH approval:** the Tailscale check from 2026-11-24 will have lapsed; the user approves the link at 7:00.
4. The recording proxy runs on the homeserver (`systemctl --user is-active mouseion-recorder`).
5. **Wake the PC** (the user's request, 2026-11-24 night; the PC went offline about 23:00): the way the gateway wakes
   it, `POST http://192.0.2.2:8790/wake` (pc-wake on the Spark, Wake-on-LAN) with the gateway's `PC_WAKE_KEY`.
   Works from sleep; from a shutdown the PC would stop at the Windows login and WSL would not start.

## The run

`record.sh` (copied to `~/mouseion/bin/record.sh` on the PC) pauses `fast` with the flag file, keeps Windows awake
for at most 3 hours, runs Harbor, and undoes both on exit. Check the exact Harbor flags against `harbor run --help`
first (task filter, jobs folder, job name).

## After the run

- For each trial: the recording `recordings/<trial>.jsonl` on the homeserver, pi's session file and install record in
  the trial folder on the PC.
- Replay each recording through the rebuild; note identical / not identical and which gaps showed (NOTES.md).
- Write the results here: per task the reward, the number of model calls, the replay verdict, the differences.

## Results (2026-11-25)

**Ran** 07:28–07:40 Berlin (11 min 40 s in Harbor), job `pi-1.5.2-rec1` in `~/mouseion/tb/jobs/` on the PC. All ten
trials ran; no exceptions. Replay reports in `replays/<trial>.txt`, rewards in `replays/rewards.tsv`.

| Task | Reward | Model calls | Tool calls | Largest prompt (tokens) | Replay |
|---|---|---|---|---|---|
| cobol-modernization | 1 | 52 | 57 (bash 50, write 3, edit 3, read 1) | 119,551 | identical, 52/52 same bytes |
| constraints-scheduling | 1 | 4 | 3 | 5,129 | identical, 4/4 same bytes |
| fix-git | 1 | 8 | 8 | 4,605 | identical, 8/8 same bytes |
| log-summary-date-ranges | 1 | 4 | 3 | 3,879 | identical, 4/4 same bytes |
| nginx-request-logging | 1 | 11 | 12 | 4,014 | identical, 11/11 same bytes |
| openssl-selfsigned-cert | 1 | 6 | 6 | 3,442 | identical, 6/6 same bytes |
| overfull-hbox | 1 | 16 | 17 | 14,445 | identical, 16/16 same bytes |
| polyglot-c-py | 1 | 7 | 6 | 3,121 | identical, 7/7 same bytes |
| regex-log | 0 | 9 | 8 | 11,359 | identical, 9/9 same bytes |
| sqlite-db-truncate | 1 | 6 | 5 | 19,181 | identical, 6/6 same bytes |

**Verdict: the rebuild is token-identical to pi 1.5.2 on all ten recordings, and byte-identical: 123 of 123
requests.** No request failed or was retried. The replay check compares the JSON (keys sorted) and, since this run,
the raw bytes too (`run.ts` reports both).

**Fausth gaps (NOTES.md):** 1 (tool order), 2 (call ids), 3 (argument text) and 6 (host values in the prompt) came
up in every trial; the host-side workarounds held. 4 (repair before checking), 5 (texts the engine writes) and 7
(compaction) never came up: the model made no malformed, unknown or invalid call, and the largest prompt stayed far
below the compaction point (200,000 − 16,384). They need runs that provoke them.

**What it does not show:** replay feeds pi's recorded tool results, so `tools.ts` (the rebuilt tools) is not tested
by it. One model and one API path (Chat Completions, streaming, reasoning returned as `reasoning_content`).

**Run notes:**
- **Waking:** the PC had been shut down since about 00:11. The wake at 07:00:16 (pc-wake, Wake-on-LAN) booted
  Windows at 07:00:28; WSL and `fast` came up at 07:01:07, eight minutes before anyone logged in to Windows (07:09).
  That answers the PC's open "cold boot without login" check: it works. Sleep/resume is still untested.
- **SSH:** the Tailscale check link stayed the same across restarted ssh attempts; approved 07:26.
- **Harbor flags:** `-t` runs one task from the registry; the task filter is `-i/--include-task-name`. Fixed in
  `record.sh` before the run.
- **Keep-awake:** record.sh's inline PowerShell failed on quoting (type `[W.P]` not found), so it held nothing. A
  separate `keepawake.ps1` (holds the system awake while the pause flag exists) was started by hand at 07:29 and the
  broken loop stopped; `record.sh` now starts `keepawake.ps1` itself after setting the flag.
- The pause flag was removed at 07:40 and the keep-awake ended at 07:40:25.
- The PC went offline at about 07:45, five minutes after the pause ended (its usual idle sleep, or switched off), before
  `fast` was seen back. The gateway wakes it when `fast` is next needed.
