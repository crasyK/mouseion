# Goose 1.61.1, recording run 1 (prepared 2026-11-30, recorded 2026-11-30 and 2026-12-02)

**Goal:** the first recordings of the original Goose 1.61.1, to replay through the rebuild
(`harnesses/goose/1.61.1`, Rust runner `goose-rebuild replay`) for two verdicts: token-identical (main and compaction
requests) and wire-identical (every request the proxy recorded, the `/v1/models` probe included). Not a scored study:
rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the earlier
runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 11 (windows and limits as
shipped, high effort set per harness, everything pinned, telemetry off where a setting exists) and items 23–24 of
`docs/overnight-2026-11-26.md` (version 1.61.1; `/v1` stripped from `OPENAI_HOST`; a custom provider file that sends
`reasoning_effort: "high"`). Open for the user: `harnesses/goose/1.61.1/NOTES.md`, "For the user" (nothing blocks the
run).

## Setup

| Item | Value |
|---|---|
| Harness | Goose `1.61.1` (release archive `goose-x86_64-unknown-linux-gnu.tar.gz` from github.com/aaif-goose/goose, sha256 `f578c76447adf07f561201f1984318accc8f907f53e8bc07c350fe31b9c4264b`) via Harbor 0.27.0's `Goose` adapter, wrapper `mouseion_goose.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/goose-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name); the archive installed by sha256 instead of `download_cli.sh \| bash` (`stable`, from `block/`); `OPENAI_HOST` without `/v1`; `~/.config/goose/custom_providers/kit.json` (engine `openai`, base URL = the proxy without `/v1`, `api_key_env: KIT_API_KEY`, model `kit.glm-5.3-flash` with `request_params: {"reasoning_effort": "high"}`, no `context_limit`) written right before `goose run`, which runs with `GOOSE_PROVIDER=kit`, `KIT_API_KEY` = the proxy key, `GOOSE_TELEMETRY_OFF=1`, `GOOSE_DISABLE_KEYRING=true`; after the run `goose --version` and the binary's sha256 → `agent/install.txt`, `~/.config/goose` → `agent/home.tgz` |
| Command (Harbor's) | `goose run --recipe ~/runtime-recipe.yaml --output-format stream-json 2>&1 \| stdbuf -oL tee /logs/agent/goose.txt`; the recipe (`yaml.dump`: title `runtime-task`, Harbor's `instructions`, the task as `prompt`, extensions developer + todo) and `~/.config/goose/config.yaml` (developer with timeout 300, todo, summon) as Harbor writes them |
| Environment (Harbor's) | `OPENAI_HOST`, `OPENAI_API_KEY`, `GOOSE_MODEL=kit.glm-5.3-flash`, `GOOSE_THINKING_EFFORT=high` (no effect for this model), `XDG_DATA_HOME=/logs/agent/goose/xdg-data` (the sessions database), `XDG_STATE_HOME=/logs/agent/goose/xdg-state`; `GOOSE_PROVIDER` replaced as above |
| Model | `kit.glm-5.3-flash` through the recording proxy (`http://192.0.2.1:8788/r/<trial>`, Goose appends `/v1/chat/completions`), Chat Completions, streamed |
| Effort | `"reasoning_effort":"high"`, the body's last member, from the provider file's `request_params` |
| Window, limits | as shipped: `max_tokens` 131,072 (Goose's registry entry for GLM 5.3 Flash); Goose finds no context length in KIT's `/v1/models` answer and compacts in-thread at 225,000 tokens (its cap below 80 % of the context limit); `GOOSE_MAX_TURNS` 1000 |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs; Goose sends no keyless request and no probe outside `/v1` |

**Expected in each recording** (from the static rebuild and its offline check against the release binary,
`harnesses/goose/1.61.1/checks/static_check.sh`):
- one `GET /v1/models` (with the key) before the first chat request;
- chat requests `{"model","messages","tools","tool_choice":"auto","max_tokens":131072,"stream":true,
  "stream_options":{"include_usage":true},"reasoning_effort":"high"}`: the 3,978-character system prompt, eight tools
  (`analyze`, `edit`, `load_skill`, `read_image`, `shell`, `todo__todo_write`, `tree`, `write`), the task joined with a
  `<turn-context>` block (time to the minute, `/app`, todo notes); a new `<turn-context>` user message after a todo
  change; earlier calls' arguments compact (`{"command":"ls"}`); parallel calls' results in the order they finished;
- the same body again after an HTTP error (at most four attempts; then Goose exits 1);
- "The model returned an empty response. Try again." / "You did some thinking but did not produce an answer. Please
  continue." after an empty or thinking-only reply (at most three in a row);
- a compaction (the conversation plus Goose's summary instruction, then the summary, a fixed assistant line and the
  task) only past about 225,000 tokens;
- nothing after the last reply (Goose exits right after it), no title.

**The rebuild doesn't cover yet** (NOTES.md gaps 7–10): a context-length error or an unusable compaction reply
(Goose then sends a standalone summary request: the replay stops there, "as far as recorded"); the compaction trigger
and "an empty reply after successful tool results ends the run" are taken from the recording, not computed. A
recording with one of these shows it in the report.

## The run

`record-goose.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Copy this folder to `~/mouseion/goose-rec1/` on the PC first. Optional, before: `check_wrapper.py`
(a Python with `harbor==0.27.0`, `PYTHONPATH=.`) prints every command the wrapper makes, nothing executed. Smoke first:

```bash
ONLY="fix-git" JOB=goose-1.61.1-smoke ./record-goose.sh
```

It should confirm: the install (`install.txt` shows `1.61.1` and the binary's sha256
`ca29f0be04243b8d8e2f670a254b83d8943fe2e4250c4a8848ecc486a8623248`), the proxy URL with the trial name and a single
`/v1`, `"reasoning_effort":"high"` last in the first request, and a clean replay
(`harnesses/goose/1.61.1/target/release/goose-rebuild replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-goose.sh
```

## Results

All recordings in `manifest.json` replay **token-, byte- and wire-identical** (`python3 tools/verify.py --run goose`:
12 of 12, 2026-12-02). Replay command (the manifest's `runner`):
`cargo run --release -q --manifest-path harnesses/goose/1.61.1/Cargo.toml -- replay recordings/<trial>.jsonl`.

| Job | Trial | Reward | Chat requests | Verdict |
|---|---|---|---|---|
| goose-1.61.1-smoke (2026-11-30) | fix-git__NNPHj8k | 1 | 9 | token-, byte-, wire-identical |
| goose-1.61.1-smoke (2026-12-02) | fix-git__xJeuFEU | 1 | 7 | token-, byte-, wire-identical |
| goose-1.61.1-rec1 (2026-12-02) | cobol-modernization__G69fXbu | 1 | 22 | token-, byte-, wire-identical |
| | constraints-scheduling__CCSTHjq | 1 | 4 | token-, byte-, wire-identical |
| | fix-git__NTsgLTW | 1 | 7 | token-, byte-, wire-identical |
| | log-summary-date-ranges__NWuR8do | 1 | 6 | token-, byte-, wire-identical |
| | nginx-request-logging__uYWUUGt | 1 | 12 | token-, byte-, wire-identical |
| | openssl-selfsigned-cert__6x5ofFW | 0 | 12 | token-, byte-, wire-identical |
| | overfull-hbox__nwEHamB | 1 | 14 | token-, byte-, wire-identical |
| | polyglot-c-py__HkYS36Z | 1 | 8 | token-, byte-, wire-identical (after the fix below) |
| | regex-log__Xr8RYJB | 1 | 14 | token-, byte-, wire-identical |
| | sqlite-db-truncate__YZGUoei | 1 | 6 | token-, byte-, wire-identical |

Not in the manifest: a partial set from 2026-12-01 (`fix-git__j4pnr5g` and 7 tasks: `cobol-modernization__LMkRksf`,
`constraints-scheduling__QPwLk2a`, `fix-git__RppFiS9`, `log-summary-date-ranges__AsVZzgU`,
`nginx-request-logging__YZS38Kv`, `openssl-selfsigned-cert__xMQzcLa`, `sqlite-db-truncate__DEbA28z`); all replay
token- and wire-identical too.

**polyglot-c-py__HkYS36Z, seq 2: a stream that broke off upstream.** KIT streamed 153 s of reasoning, then the
connection to KIT broke (`error: IncompleteRead`, no `finish_reason`, no `[DONE]`; seq 7, 141 s, finished normally).
The recorder answers HTTP/1.0 without a length, so it just closed the connection and Goose saw a clean end of the body:
its reader stops there as at `[DONE]`, the reply was thinking only, and Goose sent its thinking nudge (seq 3) and went
on. The first replay took the recorder's `error` for a broken connection and ended the run there ("Goose gave up on a
request"). Not a timing matter (Goose's read timeout is 600 s). Fixed in the rebuild's replay (a recorded break reaches
Goose as a clean end); scenario `s14-cut-thinking` checks it against the binary (`checks/static_check.sh`, ALL OK).
