# Trae Agent under Harbor 0.27.0

Adapter: `harbor/agents/installed/trae_agent.py` (`TraeAgent`, agent name `trae-agent`, capabilities `base_url`,
`atif`). Its commands were captured with a stand-in environment (`drivers/harbor_cmd.py`, nothing executed) for
`openai/kit.glm-5.3-flash` (default, and with `--api-format openai_chat_completions`) and
`openrouter/kit.glm-5.3-flash`, base URL `http://192.0.2.1:8788/r/__TRIAL__/v1`.

## 1. What the adapter does

1. **Install** (root: `curl`, `git` if missing; then as the agent user):
   `if ! command -v uv; then curl -LsSf https://astral.sh/uv/install.sh | sh; fi && uv tool install --python 3.12
   "trae-agent[test,evaluation] @ git+https://github.com/bytedance/trae-agent.git@<version>" && trae-cli --help`
   (`@<version>` only when the trial passes `version`). No lockfile, no constraints: newest dependencies at install
   time. **Today this fails** at `trae-cli --help` (README: pydantic 2.14 vs `mcp==1.12.2`).
2. **Config** `/logs/agent/trae_config.yaml` (written by a shell heredoc, `yaml.dump(sort_keys=False)`):
   `agents.trae_agent: {enable_lakeview: false, model: runtime_model, max_steps: 200, tools: [bash,
   str_replace_based_edit_tool, sequentialthinking, task_done]}`, `model_providers.<p>: {api_key: <key>, provider: <p>,
   base_url: <url>}`, `models.runtime_model: {model_provider: <p>, model: <model>, max_tokens: 16384, temperature: 0.7,
   top_p: 0.95, top_k: 20, max_retries: 10, parallel_tool_calls: true}` (all adapter options: `--ak max_steps=…`,
   `temperature`, `max_tokens`, `top_p`, `top_k`). `<p>` = `openai` for `openai/…` **and** for any `--api-format`;
   `openrouter` for `openrouter/…` without `--api-format`. Env: `OPENAI_API_KEY` (or `OPENROUTER_API_KEY`).
3. **Run** `export PATH="$HOME/.local/bin:$PATH"; trae-cli run --config-file /logs/agent/trae_config.yaml
   --working-dir . --trajectory-file /logs/agent/trae-trajectory.json --patch-path /logs/agent/trae-agent.patch
   --console-type simple '<task>' 2>&1 | stdbuf -oL tee /logs/agent/trae-agent.txt`.
4. **After:** `sed` masks the key in the config file (`api_key: sk-D********`); the trajectory becomes ATIF.

The base URL is written into the config by a command, so `MouseionAgent`'s `__TRIAL__` replacement in commands covers
it. No effort option exists (README "For the user" 3).

## 2. What our wrapper must change, and why

Shape: `class MouseionTraeAgent(MouseionAgent, TraeAgent)`.

| # | Change | Why |
|---|---|---|
| 1 | **Constrain the dependencies**: upload `constraints-uvlock.txt` (this folder's `drivers/`) to `/tmp/trae-constraints.txt` and run `uv tool install --python 3.12 -c /tmp/trae-constraints.txt "…@e839e559…"` (via `edit_command`; `-c` is what was tested here, `UV_CONSTRAINT=…` in the install's environment should do the same, untested) | the unpinned install fails today and would drift tomorrow; decision 11 (pinned, frozen). Choice of set: README "For the user" 2 |
| 2 | `--ak version=e839e559ac61bdd0e057c375dd1dee391fee797d` | the commit, not "whatever main is" |
| 3 | Pin uv's Python too: `--python 3.12.13` (optional) | only `X-Stainless-Runtime-Version` changes with the patch version; bodies don't |
| 4 | Model name by route (README "For the user" 1): (a) `openai/kit.glm-5.3-flash`, no `--api-format` (Responses; needs the proxy's translation), or (b) `openrouter/kit.glm-5.3-flash`, no `--api-format`, key from `MOUSEION_PROXY_KEY` into `OPENROUTER_API_KEY` (Chat Completions) | Harbor maps every `--api-format` to Trae's `openai` provider |
| 5 | Nothing for effort | Trae has no setting; the proxy never edits requests (decision 11; as fx) |
| 6 | `HOME_DIRS = ("~/.trae-agent",)`; `INSTALL_RECORD = "trae-cli --version; uv tool list --show-paths; uv pip freeze --python $HOME/.local/share/uv/tools/trae-agent/bin/python"` | the exact versions installed (the SDK decides key order); the trajectory and patch are already in `/logs/agent` |
| 7 | no `POST_EXIT_WAIT` | nothing is sent after the last reply |

Keep: the adapter's sampling options (temperature 0.7, top_p 0.95, 16,384 tokens, 10 retries, 200 steps), Lakeview
off, tools as listed, `--console-type simple` (as shipped).

## 3. Decisions 10–11 applied

| Setting | Value |
|---|---|
| windows, output limits | Harbor's `max_tokens: 16384`; Trae has no window and never compacts |
| effort | none (no setting exists) — to confirm, as for fx |
| failing side calls | none exist |
| pinning | commit `e839e55` + a constraint set (open: which) |
| telemetry | none exists |
| proxy | never edits requests; route (a) needs its Responses translation |
