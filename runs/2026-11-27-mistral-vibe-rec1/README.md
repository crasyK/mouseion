# Mistral Vibe 3.1.5, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original Mistral Vibe 3.1.5, to replay through the rebuild
(`harnesses/mistral-vibe/3.1.5/run.py replay`) for two verdicts: token-identical (agent requests, retries,
output-limit re-asks, compaction requests) and wire-identical (every request the proxy recorded). Not a scored study:
rewards are noted, nothing is compared.

**Decisions it follows:** the briefs (`docs/briefs/entry-overnight.md`, `new-entry.md`): the same 10 tasks and model
as the earlier runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 10–17 and
item 33 of `docs/overnight-2026-11-26.md` (Vibe 3.1.5; Harbor's temperature 0.2; no `trajectory.json` for Vibe 3.x;
nothing from the proprietary `mistralai-vibe-harness` quoted or copied); the proxy never edits requests. Open for the
user: `harnesses/mistral-vibe/3.1.5/NOTES.md`, "For the user" (nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | Mistral Vibe `3.1.5` (PyPI `mistral-vibe==3.1.5`, x86-64 wheel sha256 `ff9237c3…e7ca`, all 100 dependencies pinned by the wheel) via Harbor 0.27.0's `Vibe` adapter, wrapper `mouseion_mistral_vibe.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/mistral-vibe-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `api_base` of the `config.toml` Harbor writes); after the run `vibe --version`, `uv --version`, the tool's Python version and `uv pip freeze` of its environment → `agent/install.txt` |
| Install (Harbor's) | uv (astral.sh installer if missing), `UV_OFFLINE=0 uv tool install --python 3.12 mistral-vibe==3.1.5 && vibe --version` |
| Command (Harbor's) | `vibe --auto-approve --trust --output text --prompt=<task, shell-quoted> 2>&1 </dev/null \| tee /logs/agent/vibe.txt` (`vibe` execs the Rust `vibe-rs`, which starts the Python `vibe-app-server`; every request comes from Python) |
| Environment, config (Harbor's) | `VIBE_HOME=/logs/agent/vibe-home` (config, session journal, saved large outputs: all in the trial's logs), `MOUSEION_PROXY_KEY`; `config.toml`: provider `runtime-openai`, backend `generic`, `api_style = "openai"`, `api_key_env_var = "MOUSEION_PROXY_KEY"`, model `kit.glm-5.3-flash` with `temperature = 0.2`, `thinking = "high"`; telemetry, update checks, auto-update, notifications off |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `high` through Harbor's own option (`--ak reasoning_effort=high` → `thinking = "high"` → `"reasoning_effort": "high"` on every agent request; the standalone compaction summary sends `"none"`) |
| Window, limits | as shipped: the window is unknown for the model, so Vibe assumes 262,144 tokens and compacts at 202,144 estimated; no `max_tokens`; no turn limit; output-limit recovery up to 6 re-asks |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs (records probes outside `/v1` and keyless requests; Vibe sends neither) |

**Expected in each recording** (from the static rebuild and its offline check against Vibe's own program):
- agent requests: `{"model": …, "messages": […], "temperature": 0.2, "reasoning_effort": "high", "tools": [10],
  "stream": true, "stream_options": {"include_usage": true}}`, written with Python's default separators (a space after
  every `,` and `:`), headers `user-agent: Mistral-Vibe/3.1.5` and `x-affinity: <session id>`; a 19 KB system prompt
  with `Absolute path: /app`, the git snapshot of `/app`, any `AGENTS.md`, and `/logs/agent/vibe-home/…` in the plugin
  path; the task as the first user message, verbatim;
- earlier calls' arguments as KIT streamed them (`{"command": "…"}`), `"{}"` for arguments that don't parse;
  reasoning sent back as `reasoning_content`; tool results as compact JSON with sorted keys, or past 16,000
  characters a `<system>` note naming a file under `/logs/agent/vibe-home/logs/session/unified/<id>/tool-results/`
  with an excerpt and an inferred type;
- an identical re-send after an HTTP error, a stream without chunks or a reply whose calls all lack a name;
- a reply cut at the output limit (`finish_reason: length`) discarded and re-asked with a feedback user message;
- a compaction only past about 202,144 estimated tokens: first the same request with the newest result stubbed and
  the CONTEXT CHECKPOINT COMPACTION instruction last, else a standalone summarizer request (no tools,
  `reasoning_effort: "none"`), then a context of user messages around the summary;
- nothing after the final answer; no title, no probe, no model list.

**Known not pinned:** uv's version and CPython 3.12's patch level (both recorded in `install.txt`); neither writes
the wire.

**The rebuild doesn't cover yet** (NOTES.md): subagents (`tools.agents.*` inside `run_typescript`: their requests
would interleave), background processes and their notifications, the stream-stall recovery, the repeated-failure
stop, MCP. A recording with one of these shows NOT IDENTICAL at that request; the report names it.

## The run

`record-mistral-vibe.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake,
runs Harbor, undoes both on exit. Copy this folder to `~/mouseion/mistral-vibe-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=mistral-vibe-3.1.5-smoke ./record-mistral-vibe.sh
```

It should confirm: the install (`install.txt` shows `3.1.5` and the pinned set, e.g. `httpx2==2.16.0`), the proxy
URL with the trial name, `"temperature": 0.2` and `"reasoning_effort": "high"` in the first request, and a clean
replay (`.venv/bin/python harnesses/mistral-vibe/3.1.5/run.py replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-mistral-vibe.sh
```

Wrapper check (Harbor 0.27.0 in a scratch venv; nothing executed): `PYTHONPATH=. <harbor venv>/bin/python
check_wrapper.py <outdir>` → all `ok` (2026-11-30).

## Results

(to fill in after the run)
