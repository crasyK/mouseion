# dsh 0.2.2-rc.1 under Harbor 0.27.0: our own wrapper

Harbor 0.27.0 ships **no** dsh adapter, so the wrapper is ours: a `BaseInstalledAgent` subclass with `MouseionAgent`
mixed in first, modelled on the board's `HFDeepSeekHarness` (`hlb/harbor_ext/agents.py`, which ran on Harbor 0.24) and
on Harbor's `pi.py` / `kimi_code.py` for the install idiom. Nothing was run under Harbor.

## 1. What the board did (reference)

```bash
# install (as the agent user)
set -euo pipefail; <nvm v0.40.2, nvm install 24, alias default 24> && npm install -g @deepseek-ai/dsh@0.2.2-rc.1 && dsh --version
# run
. ~/.nvm/nvm.sh --no-use && nvm use 24 >/dev/null && DSH_HOME=/tmp/hlb-dsh-home dsh headless --patch /tmp/hlb-dsh-patch.yml \
  --json --permission-mode danger-full-access -- '<task>' </dev/null 2>/logs/agent/dsh-stderr.txt | stdbuf -oL tee /logs/agent/dsh.jsonl
# after
cp -r /tmp/hlb-dsh-home/sessions /logs/agent/dsh-sessions
```

Patch (YAML list of profile patches): route `hlb` of `llm-pi-ai` (`apiKeyEnv`, `api: openai-completions`, `baseURL` of
its meter, `reasoning: <effort>`, `compat: {supportsDeveloperRole: false}`, one model with `contextWindow`, `maxTokens`,
`reasoningEfforts` low…max as themselves, `input`); `agent-default-model` → that route and model; `tool-web` with
`search: false, fetch: true, searchTimeoutMs: 60000`. Node ≥24.9 is required (`engines`).

## 2. What our wrapper must do

| Step | What | Why |
|---|---|---|
| Install | as root: `curl` if missing; as agent: nvm v0.40.2 + `nvm install 24`, `npm install -g @deepseek-ai/dsh@0.2.2-rc.1`, `dsh --version` | Node 24 (dsh refuses older); same as the board |
| Patch file | upload `drivers/dsh-patch-mouseion.yml` with `baseURL: http://192.0.2.1:8788/r/<trial>/v1` (write `__TRIAL__` and let `MouseionAgent.trial_url` replace it, or call `self.trial_url()` when writing the file in Python), `apiKeyEnv: MOUSEION_PROXY_KEY`, model `kit.glm-5.3-flash`, `reasoning: high`, `reasoningEfforts` low…max, `compat.supportsDeveloperRole: false`, web search off | one recording per trial; effort high; the compat flag keeps the system role `system` whatever pi-ai npm resolves (`pi-shared.md`) |
| Limits | **leave `contextWindow`, `maxTokens`, `input` unset** (recommended, as shipped: 1,000,000 / 128,000 / text) | the user's choice (README "For the user"); declaring KIT's window changes the compaction point and the clamp |
| Run | `. ~/.nvm/nvm.sh --no-use && nvm use 24 >/dev/null && DSH_HOME=/tmp/mouseion-dsh-home dsh headless --patch /tmp/mouseion-dsh-patch.yml --json --permission-mode danger-full-access -- <shlex-quoted task> </dev/null 2>/logs/agent/dsh-stderr.txt \| stdbuf -oL tee /logs/agent/dsh.jsonl`, env `MOUSEION_PROXY_KEY` | the board's command. Telemetry stays at its default (`FEEDBACK_ONLY`: nothing is uploaded without `/feedback`); `DSH_TELEMETRY_MODE=DISABLED` would be belt and braces but is not as shipped (and the shell's `$DSH_*` facts could expose it to the model) |
| Task | as one argv word after `--` (the board's `shlex.quote`), or through an env var as Harbor's own adapters do (`"$DSH_TASK"`) | arrives verbatim; `-` would read stdin |
| Home | `HOME_DIRS = ("/tmp/mouseion-dsh-home",)` | the session log (`session.v4.jsonl.zstd`) holds every message with reasoning, raw arguments, the request header with tools, the title request and per-step usage: the replay inputs |
| Install record | `INSTALL_RECORD = '. ~/.nvm/nvm.sh --no-use; nvm use 24 >/dev/null; dsh --version; node --version; npm ls -g --all 2>/dev/null \| grep -E "dsh@\|pi-ai@\|pi-schema@\|openai@"'` | pi-ai and the OpenAI SDK are resolved at install time (caret ranges) |
| Run mark / post-exit | `RUN_MARK = "dsh headless"`, no `POST_EXIT_WAIT` | nothing follows the last reply; the title call runs at the start |
| ATIF | optional: the board's `trajectories.deepseek_harness` parser reads `dsh.jsonl` (strings capped at 8 KiB there) | not needed for the recording |

## 3. Harbor flags in our run script

`harbor run -a mouseion_dsh:MouseionDsh -m openai/kit.glm-5.3-flash --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1"
--api-key-name MOUSEION_PROXY_KEY --ak version=0.2.2-rc.1 …`: the wrapper reads the base URL and key name from Harbor's
model settings (as the board's wiring did) and writes them into the patch; Harbor's `--effort` is not involved (the
patch's `reasoning: high` sets it).

## 4. Points to check in the first smoke trial

- KIT accepts `max_completion_tokens: 128000` (if it refuses, declare `maxTokens`/`contextWindow`, the user's call).
- KIT's stream: reasoning arrives as `reasoning_content` and goes back under that name (`request-assembly.md` §4.1).
- The title call appears once, early, with `reasoning_effort: "low"`.
