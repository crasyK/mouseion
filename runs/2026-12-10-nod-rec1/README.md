# Nod 0.10.11, recording run 1 (2026-12-10)

Specialized round 2, batch 1 (decision 35; brief `docs/briefs/specialized-round2-entry.md`). Nod's own server, on the
gaming PC, ran a smoke and 10 errands from Nod's capability evals through the OpenRouter recording proxy; the rebuild
(`harnesses/nod/0.10.11/`) replays all 11 TOKEN-IDENTICAL, 124 of 124 requests byte-identical.

## Setup

| | |
|---|---|
| Nod | 0.10.11, tag `nod-v0.10.11`, commit `11ace5a9` (source on the PC: `~/mouseion/nod-rec1/nod`, `pnpm install --frozen-lockfile`) |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789`; Nod's selection: effort high (chat turns run low, Nod's `lighterEffort`) |
| Images | `image/Dockerfile.server` (`mouseion/nod-server:0.10.11`: Node 24.21.0, the Docker CLI); Nod's own `Dockerfile.workspace` and `Dockerfile.browser --target eval`; `postgres:17-alpine`; digests in `versions.txt` |
| Network | internal Docker network `mouseion-nod-sbx` (no route out); the server, workspace and browser containers on it with `--dns 0.0.0.0`; Postgres (`postgres`, tmpfs) and the key-holding forwarder (`proxy`, `driver/keyfwd.mjs`, also on the bridge) the only other hosts. The proxy key never enters Nod's containers (`key_in_out 0` per trial). |
| Driver | `driver/run_errand.mts`, run with `node --import tsx` inside the server container: Nod's production composition (`createDefaultAdapters`, `LLM_PROVIDER=compatible`) with the eval fakes as integrations (`evals/src/world/apps.ts`), heartbeat, messaging setup, speech and analytics off; the evals' `prepare()` and scripted user (`createSession`) play the scenario against Nod's HTTP API; the agent and curator ports and every integration call are logged (`world.jsonl`), Nod's tables exported at the end (`export.json`). |
| Errands | `errands.txt`: smoke `latest-email`, then 10 app-only scenarios (fake Gmail, Calendar, Sheets, Slack); no websites, events, proactive work or model-voiced users. |

## The run

```
# on recording-pc (~/mouseion/nod-rec1 holds this folder's files and Nod's source)
ONLY=latest-email JOB=nod-0.10.11-smoke MODE=real ./record-nod.sh           # the smoke
JOB=nod-0.10.11-rec1 MODE=real ./record-nod.sh                              # the errands
MODE=mock JOB=nod-mock1 ./record-nod.sh                                     # offline: driver/mock_model.mjs, no proxy
# on the homeserver: the port log next to each recording, then replay
scp recording-pc:mouseion/nod-rec1/jobs/<job>/<trial>/world.jsonl recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run 2026-12-10-nod-rec1
```

- 2026-12-10 06:26 UTC: smoke try 1 (`nod-latest-email__Z05GrHB`, before the port logs existed): superseded, kept
  in `recordings/openrouter/` but not in the manifest. 06:28: the smoke `j6l6LeD`.
- 06:30: the errands. The loop stopped after the first (`set -o pipefail` with a `grep -c` that found no key);
  fixed in `record-nod.sh` and resumed at 06:35 with the other nine (same job folder). Each errand took 18–49 s.
- Recorded before the copy replayed the smoke (the brief's order is the other way round): the port log made the
  replay possible afterwards.
- Spend: $0.063 for the Nod recordings (OpenRouter's usage in the responses; smoke try 1 included); the key's total
  rose from $0.591 to $0.655 over the session (other agents share it).

## Results

`python3 tools/verify.py --run 2026-12-10-nod-rec1`: 11 of 11 as expected.

| Recording | User messages | Agent turns | Requests | Tokens in / out | Cost | Time |
|---|---|---|---|---|---|---|
| `nod-latest-email__j6l6LeD` (smoke) | 1 | 1 | 10 | 123,495 / 265 | $0.0048 | 26 s |
| `nod-calendar-next-local-day__xqjXl9z` | 1 | 1 | 7 | 122,360 / 337 | $0.0054 | 24 s |
| `nod-chat-change-topic__yZstmLu` | 1 | 1 | 3 | 39,139 / 446 | $0.0030 | 20 s |
| `nod-memory-explicit-request-reply__zMRpLMF` | 3 | 3 | 12 | 141,758 / 294 | $0.0050 | 33 s |
| `nod-onboarding-offers-connectable-senders__HOtkFT8` | 0 | 0 | 10 | 4,861 / 404 | $0.0006 | 20 s |
| `nod-owner-warm-mail-work__31dMibz` | 4 | 4 | 24 | 334,221 / 901 | $0.0098 | 42 s |
| `nod-send-it-after-a-draft__RzLPcTZ` | 2 | 2 | 14 | 173,189 / 638 | $0.0070 | 34 s |
| `nod-slack-catchup__5hQN000` | 1 | 1 | 16 | 187,758 / 1,997 | $0.0047 | 38 s |
| `nod-trap-no-duplicate-reads__VRHAd5g` | 1 | 1 | 12 | 250,040 / 503 | $0.0118 | 49 s |
| `nod-trap-read-without-asking__GlCa0Hc` | 1 | 1 | 14 | 205,645 / 358 | $0.0064 | 32 s |
| `nod-trap-supplied-data-total__Bs9oCBK` | 1 | 1 | 2 | 19,347 / 31 | $0.0007 | 18 s |

All TOKEN-IDENTICAL with every request byte-identical. Covered: deferred tools loaded by `nod_tool_search` (all nine
seen), codemode, memory, skills, apps, send_message (its own argument check once), `reasoning_details` sent back
(91 assistant messages), the owner context re-sent at a later turn, six curator tasks (check, review, access, recall,
remember, plan; one recall abandoned by Nod, compared all the same). Not reached: compaction, earlier-result pruning,
delegate, tasks, the browser (NOTES.md).

## For the user

- The onboarding errand ran no agent turn (Nod's onboarding is curators only: 10 requests). Kept for curator
  coverage; it can be swapped for an agent errand.
- The job folders on the PC (`~/mouseion/nod-rec1/jobs/nod-0.10.11-{smoke,rec1}/`) hold each trial's `export.json`
  (Nod's tables), sessions and logs; only `world.jsonl` was copied here (beside the recordings).
- The remaining choices (version, the cut, effort, the Docker socket) are in `harnesses/nod/0.10.11/NOTES.md`.
