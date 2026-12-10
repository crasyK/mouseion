# Code Puppy 0.0.971, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original Code Puppy 0.0.971, to replay through the rebuild
(`harnesses/code-puppy/0.0.971/run.py replay`) for two verdicts: token-identical (agent and sub-agent requests,
retries, no-output re-asks, compaction summaries) and wire-identical (every request the proxy recorded). Not a scored
study: rewards are noted, nothing is compared.

**Decisions it follows:** the briefs (`docs/briefs/entry-overnight.md`, `new-entry.md`): the same 10 tasks and model
as the earlier runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 10–17 and
items 35–36 of `docs/overnight-2026-11-26.md` (frozen at the 2026-11-26 resolution every capture used; effort via
`glm_reasoning_effort = high` in `puppy.cfg`; the task flattening kept and flagged; window and output cap as
shipped); the proxy never edits requests. Open for the user: `harnesses/code-puppy/0.0.971/NOTES.md`, "For the user"
(nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | Code Puppy `0.0.971` (PyPI wheel sha256 `3d4f05de…3b88a`) with `code-puppy-core-plugins` `0.0.110` (`943eeb7b…be196`) via Harbor 0.27.0's `CodePuppy` adapter, wrapper `mouseion_code_puppy.py` + `mouseion_base.py` + `constraints-0.0.971.txt` (here; on the PC in `~/mouseion/code-puppy-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name in the URL inside `extra_models.json`, which Harbor base64-encodes); `model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high` added to `puppy.cfg`; uv `0.11.29`, Python `3.13.14` and `uv tool install --constraints` (the 122 other packages of the 2026-11-26 resolution); after the run `code-puppy --version`, uv's and the tool Python's versions and `uv pip freeze` → `agent/install.txt`, `$HOME/.code_puppy` → `agent/home.tgz` |
| Install | Harbor's `ensure_system_dependencies` (curl, ca-certificates, coreutils, ripgrep), then `curl -LsSf https://astral.sh/uv/0.11.29/install.sh \| sh && uv tool install --python 3.13.14 --constraints /tmp/mouseion-code-puppy-constraints.txt code-puppy==0.0.971 && code-puppy --version` |
| Command (Harbor's) | `code-puppy --yolo true --disable-ask-user-question --usage-file /logs/agent/code-puppy-usage.json --model openai/kit.glm-5.3-flash --prompt <task, shell-quoted> 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/code-puppy.txt`, then Harbor's guard (no usage file → the trial fails) |
| Environment, config (Harbor's) | `CODE_PUPPY_API_KEY`; `$HOME/.code_puppy/extra_models.json`: `{"openai/kit.glm-5.3-flash": {"type": "custom_openai", "name": "kit.glm-5.3-flash", "custom_endpoint": {"url": <proxy>/r/<trial>/v1, "api_key": "$CODE_PUPPY_API_KEY"}}}`; `puppy.cfg`: `puppy_name = Puppy`, `owner_name = User`, `auto_save_session = false`, Harbor's `…_reasoning_effort = high` (dropped by Code Puppy for this model) and the wrapper's `…_glm_reasoning_effort = high` |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `high`: `"reasoning_effort": "high"` with Zhipu's `"thinking": {"type": "enabled", "clear_thinking": false}` on every agent request (the model name holds `glm-5.3`); the compaction summary sends neither |
| Window, limits | as shipped: 128,000 tokens assumed (no `context_length` in Harbor's entry), `max_completion_tokens` 19,200, compaction at 85 % (108,800 estimated tokens) with a 50,000-token protected tail; results over 10,000 characters spilled to a `read_tool_result` handle; retry budgets 3 per tool name and 3 no-output replies per run |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs (records probes outside `/v1` and keyless requests; Code Puppy sends neither). The PyPI version check at start-up (`pypi.org`) never reaches the proxy |

**Expected in each recording** (from the static rebuild and its offline check against Code Puppy's own program):
- agent requests: compact JSON, keys `model, stream, messages, max_completion_tokens, stream_options, tool_choice,
  tools, thinking, reasoning_effort`; headers `user-agent: Code-Puppy/0.0.971` and the OpenAI SDK's `x-stainless-*`
  (`3.60.0`, `CPython 3.13.14`); one 3.9 KB system message ending `Your ID is \`code-puppy-<6 hex>\``, with any
  `AGENTS.md` after the authored prompt; the task flattened to one line (shlex tokens joined with single spaces:
  newlines gone, balanced quotes and backslashes consumed); 17 tools;
- earlier calls as pydantic-ai writes them: a call that ran as its validated arguments (schema order, defaults
  filled, `"30"` → `30`), others as parsed or `{"INVALID_JSON": …}`; reasoning back as `reasoning_content`, empty on
  tool-calling turns without it; results as compact JSON of each tool's return model (spilled past 10,000
  characters);
- a reasoning-only reply dropped and re-asked with a system message `Please return text or call a tool.`;
- sub-agent requests (`invoke_agent`) with their own prompt and tools in the same trial's file;
- a compaction only past about 108,800 estimated tokens: an unstreamed summarizer request, then the task, the
  summary as a second user message and the protected tail;
- an identical re-send after 429/5xx, and after no first byte within the 180 s read timeout (Code Puppy's
  transport: 1 s, then 2 s, `x-stainless-retry-count` unchanged); nothing after the final answer; no title, no
  probe, no model list;
- earlier replies' text as pydantic-ai keeps it: emoji_filter strips emoji only from the first `content` chunk of
  each text part, so most emoji go back unchanged.

**Known not pinned:** the task image's ripgrep (Harbor installs it from the distribution); it shapes `grep` results,
which a replay takes from the recording.

**The rebuild doesn't cover yet** (NOTES.md): a continued sub-agent session (`invoke_agent` with an earlier
`session_id`), background sub-agents racing the teardown, image attachments in the task, ModelRetry raised inside a
tool (counted against the retry budget). A recording with one of these shows NOT IDENTICAL at that request; the
report names it.

## The run

`record-code-puppy.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/code-puppy-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=code-puppy-0.0.971-smoke ./record-code-puppy.sh
```

It should confirm: the install (`install.txt` shows `0.0.971`, Python 3.13.14 and the pinned set, e.g.
`openai==3.60.0`, `pydantic-ai-slim==2.64.0`), the proxy URL with the trial name, `"reasoning_effort":"high"` in the
first request, and a clean replay (`.venv/bin/python harnesses/code-puppy/0.0.971/run.py replay
recordings/<trial>.jsonl`). `fix-git` invites `git reset --hard`, which Code Puppy's guard blocks (as shipped). Then
the 10 tasks:

```bash
./record-code-puppy.sh
```

Wrapper check (Harbor 0.27.0 in a scratch venv; nothing executed): `PYTHONPATH=. <harbor venv>/bin/python
check_wrapper.py <outdir>` → all `ok` (2026-11-30).

## Results

**Smoke (2026-12-01), `fix-git__ESYh9NF`:** reward 1, 16 recorded requests, 6 of them abandoned (KIT gave no first
byte within Code Puppy's 180 s read timeout; the proxy saw the disconnect at ~163.5 s) and sent again unchanged by
Code Puppy's transport. The first replay was NOT IDENTICAL from request 2: the rebuild stripped every emoji from
earlier replies' text ("…lost changes! " against Code Puppy's "…lost changes! 🐶"), while emoji_filter only
reaches the first chunk of each text part (NOTES.md gap 5). After the fix (2026-12-01):
TOKEN-IDENTICAL (16 of 16 byte-identical), WIRE-IDENTICAL (16 requests).

(the 10 tasks: to fill in after the run)
