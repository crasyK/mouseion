# Harbor 0.27.0: how it installs and runs Mistral Vibe

Source: `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/vibe.py` (1,056 lines). §1–2 were captured by
building the adapter with Harbor's `AgentFactory` (`-m openai/kit.glm-5.3-flash --base-url …/r/__TRIAL__/v1
--api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions --ak version=3.1.5 --ak reasoning_effort=high`)
and running `install` and `run` against a fake environment that records each `exec` (`drivers/harbor_cmd.py`). The
adapter's comments still describe Vibe 2.x (`vibe 2.17.1`).

## 1. Install (as the agent user)

`ensure_system_dependencies(curl, bash)`, then:

```bash
set -euo pipefail; if ! command -v uv &> /dev/null; then curl -LsSf https://astral.sh/uv/install.sh | sh; fi &&
export PATH="$HOME/.local/bin:$PATH" && UV_OFFLINE=0 uv tool install --python 3.12 mistral-vibe==3.1.5 && vibe --version
```

`==3.1.5` is `--ak version=3.1.5`; without it, the newest release. Every dependency is pinned by the wheel, so the
install is reproducible apart from uv and CPython 3.12's patch level. The tool's venv gets three scripts: `vibe` (the
launcher), `vibe-acp`, `vibe-app-server`.

## 2. Config and command (captured)

```bash
mkdir -p /logs/agent/vibe-home
cat > /logs/agent/vibe-home/config.toml <<'VIBE_CONFIG_EOF'
active_model = "kit.glm-5.3-flash"
enable_telemetry = false
enable_update_checks = false
enable_auto_update = false
enable_notifications = false

[[providers]]
name = "runtime-openai"
api_base = "http://192.0.2.1:8788/r/<trial>/v1"
api_key_env_var = "MOUSEION_PROXY_KEY"
backend = "generic"
api_style = "openai"

[[models]]
name = "kit.glm-5.3-flash"
provider = "runtime-openai"
alias = "kit.glm-5.3-flash"
temperature = 0.2
thinking = "high"

VIBE_CONFIG_EOF
export PATH="$HOME/.local/bin:$PATH"; vibe --auto-approve --trust --output text --prompt='<task, shell-quoted>' 2>&1 </dev/null | tee /logs/agent/vibe.txt
```

Environment: `VIBE_HOME=/logs/agent/vibe-home`, `MOUSEION_PROXY_KEY=<key>` (the key's variable name goes into the
config, the value only into the environment).

- **Endpoint:** provider `openai` → backend `generic` with `api_style = "openai"` (Chat Completions). Works as is.
- **Effort:** `--ak reasoning_effort=high` (alias `thinking`) → `thinking = "high"` → `"reasoning_effort": "high"` in
  every agent request (checked). The standalone compaction summary sends `"none"` (`compaction.md`).
- **Temperature 0.2 is Harbor's default** (`VibeOptions.temperature`), not Vibe's (a `[[models]]` entry defaults to
  1.0). As Harbor starts it, the body carries `"temperature": 0.2`.
- No pricing lines (LiteLLM's table has no price for the model), so no `--max-price`; no `--max-turns`,
  `--max-tokens`, MCP servers or skills. `--trust` skips the workspace-trust prompt (and lets project `AGENTS.md` in,
  `prompt-assembly.md`); `--auto-approve` approves every tool call; `--output text` prints only the final answer.
- Telemetry, update checks, auto-update off: no GrowthBook experiments, no Sentry crash reports from the app server
  (`crash_reports_allowed` needs `enable_telemetry`); vibe-rs initialises Sentry disabled in headless mode.

## 3. What runs

`vibe` (Python launcher) `exec`s `vibe-rs` (Rust, programmatic mode: no TUI) with `VIBE_APP_SERVER_BIN` pointing at the
venv's `vibe-app-server`; vibe-rs spawns it and drives one session over stdio JSON-RPC; the app server's Unified
Harness runtime makes the requests (`README.md`). Exit code 0 finished, 2 infrastructure failure (model API after
retries), 3 stopped (limits, `length`, refusal). The program exits once the app server has, so no request is left in
flight after the answer.

On stderr: "Reading API keys from the system keyring (set them as environment variables to skip this)"; harmless (no
keyring in a container; the key comes from the environment).

## 4. What Mouseion's wrapper must change, and why

1. **Pin the version** with `--ak version=3.1.5` (as the run scripts do for the others).
2. **Nothing for the endpoint or the effort:** both work through Harbor's own `config.toml`.
3. **No post-exit wait:** programmatic mode makes no title or summary call, and vibe-rs waits for its app server.
4. **Trajectory:** Harbor's ATIF conversion (`_get_session_chain`) looks for `vibe-home/logs/session/<dir>/
   messages.jsonl` and `meta.json` (Vibe 2.x). 3.1.5 writes `logs/session/unified/<session id>/{meta.json, CURRENT,
   journal/*.jsonl, chunks/, generations/, context-breakdown.json}`, so Harbor finds no session and writes no
   `trajectory.json`, cost or token counts. The proxy's recording doesn't need it; the replay may want the journal
   (raw tool outputs). Proposal: leave Harbor's adapter as is and copy `vibe-home/logs/` with the trial (it is already
   under `/logs/agent`, which Harbor syncs); no wire change. Alternative: add `--output-dir /logs/agent/vibe-export`
   for `export.json` (a CLI flag; it doesn't change requests, but it is a change against Harbor's command).
5. **Host values to expect in recordings:** `Absolute path: /app`, the git snapshot of `/app` (most tasks: "Not a git
   repository or git not available"), `/app/AGENTS.md` if a task has one, `/logs/agent/vibe-home/…` paths (plugin path
   in the system prompt; saved large outputs, which also carry the session id).
