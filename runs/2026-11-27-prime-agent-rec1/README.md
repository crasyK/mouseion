# Prime Agent 0.10.5, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original Prime Agent 0.10.5, to replay through the rebuild
(`harnesses/prime-agent/0.10.5/`, Rust on Fausth's Rust engine:
`cargo run --release -q --manifest-path harnesses/prime-agent/0.10.5/Cargo.toml -- replay <recording>`) for two verdicts:
token-identical and wire-identical (every request the proxy recorded is one the copy sent; headers compared as a set).
Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks, model and effort as the
earlier runs; the user's decisions 10–17 (`docs/plan-automation.md` §4) and items 23, 25 and 28 of
`docs/overnight-2026-11-26.md`: version 0.10.5, the `developer` role as shipped (KIT accepts it), telemetry off with
`DO_NOT_TRACK=1` (no request change), the Python kernel (~300 MB) installed at install time, not per trial, windows as
shipped, effort through Prime's own setting; the GLM prompt section doesn't match `kit.glm-5.3-flash` (as shipped).
Harbor 0.27.0 has no Prime Agent adapter: our own installed agent (`mouseion_prime_agent.py`) behind the shared mixin.

## Setup

| Item | Value |
|---|---|
| Harness | Prime Agent `0.10.5`: `prime-agent-0.10.5-linux-x64.tar.gz` from the GitHub release v0.10.5 (sha256 `b9f653f4…94f3b3`), installed by its own `install.sh --archive` (launcher `~/.local/bin/prime-agent`, payload `~/.local/share/prime-agent/`, executable sha256 `610d957b…2464da3` checked), the Python kernel pre-warmed at install (`~/.prime/agent/kernel-venv`), via our wrapper `mouseion_prime_agent.py` (`PrimeAgentPrint` on Harbor's `BaseInstalledAgent`) + `mouseion_base.py` (here; on the PC in `~/mouseion/prime-agent-rec1/`) |
| Wrapper changes | everything is the wrapper's (no adapter): install and checks, `~/.prime/agent/models.json`, the command, `DO_NOT_TRACK=1`, a condition-based `POST_EXIT_WAIT`, `install.txt` and `home.tgz` (the module docstring lists each and why) |
| Command | `~/.local/bin/prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high '<task>' </dev/null 2>/logs/agent/prime-agent-stderr.txt \| stdbuf -oL tee /logs/agent/prime-agent.jsonl`; cwd `/app`; then the wait (≤ 120 s, until no `prime-agent` or kernel process is left) |
| Environment | `MOUSEION_PROXY_KEY` = the proxy key (`--api-key-name`), `DO_NOT_TRACK=1` |
| Config | `~/.prime/agent/models.json`: `{"providers":{"kit":{"baseUrl":"http://192.0.2.1:8788/r/<trial>/v1","api":"openai-completions","apiKey":"MOUSEION_PROXY_KEY","models":[{"id":"kit.glm-5.3-flash","name":"kit.glm-5.3-flash","reasoning":true,"contextWindow":200000,"maxTokens":16384}]}}}` (no `compat`: `developer` role) |
| Model | `kit.glm-5.3-flash` through the recording proxy, Chat Completions, `authorization: Bearer` |
| Effort | `high` (`--thinking high` → `"reasoning_effort":"high"` on agent turns; the side requests carry none, as shipped) |
| Window, limits | models.json's 200,000 window and 16,384 output tokens (pi's recordings' values); compaction only after the run, at 167,232 tokens; no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` (the kernel install downloads ~300 MB: raise it if the smoke's setup times out) |
| Proxy | the user service on 192.0.2.1:8788 |

**Expected in each recording** (from the static rebuild and its offline check against the shipped binary,
`harnesses/prime-agent/0.10.5/NOTES.md`):
- only `POST …/chat/completions`; nothing in `_root.jsonl` from Prime (the kernel's downloads happen at install, the
  model catalog and telemetry go elsewhere or not at all);
- first request ~37 KB: `{"model","messages","stream":true,"stream_options":{"include_usage":true},"store":false,
  "max_completion_tokens":16384,"tools":[python_repl, "strict":false],"reasoning_effort":"high"}`, messages: the
  `developer` prompt (32k chars, with `/root/.local/share/prime-agent/skills/…` paths, the UTC date, `/app` and
  `Conversation log: /root/.prime/agent/sessions/<session id>.jsonl`), the `[harness-digest]` user message, the task;
- headers: `x-pi-session-id` (the prompt's session id), `idempotency-key` = `x-acp-model-request-id` (32 hex, new per
  request), in a different order in most requests; no User-Agent;
- `[bash-done pid:N exit:M]` user messages after tool results or after an answer without calls (background commands);
- after the final answer, only when the last reply's usage passes 167,232 tokens: one or two summary requests (in
  either order), the refine review, and a /refine request if the review approves; all before Prime exits;
- no retries: a failed request (5xx, a cut stream) ends the run.

**Watch in the smoke:** `agent/install.txt` (the version, the executable's sha256, the kernel venv's packages: the
install must have pre-warmed it, else the setup fails on purpose); `agent/prime-agent-stderr.txt` must not show
"setting up python kernel" (that would be the per-trial bootstrap the wrapper avoids); Prime's exit code in
`trial.log`.

**The rebuild doesn't cover yet** (NOTES.md gaps 8, 9, 11, 13): overflow recovery after a provider "context too long"
error, a compaction or refinement the model requests from the REPL, subagents (`rlm.spawn`: their requests carry
another session id and are reported as a child's), a turn the kernel ends without a new request.

**Known not pinned:** the kernel's packages (resolved from PyPI at install; recorded in `install.txt`), the task
image's tools, Python 3.11's patch version from python-build-standalone.

## Before the run

- Copy this folder to the PC (`~/mouseion/prime-agent-rec1/`). `check_wrapper.py` (a Python with `harbor==0.27.0`,
  `PYTHONPATH=.`, argv `OUTDIR`) prints every command the wrapper makes against a fake environment; checked 2026-11-30
  here (install, models.json with the trial's URL, the command with the wait, the save).
- Smoke: `ONLY="fix-git" JOB=prime-agent-0.10.5-smoke ./record-prime-agent.sh`, then replay its recording.
- Full run: `./record-prime-agent.sh` (default `JOB=prime-agent-0.10.5-rec1`); the key comes from
  `~/.config/mouseion/proxy-key` as `MOUSEION_PROXY_KEY`.

## The run

(to fill in)

## Results

(to fill in)
