# MiniMax Code 0.7.10: Harbor

Harbor 0.27.0's adapter: `harbor/agents/installed/mcode.py` (`MCode`, agent name `mcode`; unpacked copy in the
hermes-r scratch of 2026-11-25). Its exact commands for our settings were captured with `drivers/harbor_cmd.py`
(model `openai/kit.glm-5.3-flash`, base URL `http://192.0.2.1:8788/r/__TRIAL__/v1`, key variable
`MOUSEION_PROXY_KEY`, format `openai_chat_completions`, version `0.7.10`) and replayed under the jail
(`drivers/mm_prep.sh`, `mm_run.sh`).

## What the adapter does

1. **Install** (as root: `curl`, `coreutils`), then as the agent: nvm 0.40.2's install script from GitHub,
   `nvm install 22` (the newest 22.x at install time), `npm install -g @minimax-ai/code@0.7.10` (install scripts on:
   the package's `postinstall`, better-sqlite3's `prebuild-install`, `@vscode/ripgrep`'s download), `mcode --version`.
2. **Configure** (env `OPENAI_API_KEY=<key>`, `MINIMAX_DATA_DIR=/tmp/harbor-mcode`):

   ```bash
   mcode provider remove --yes custom_provider:harbor-openai < /dev/null > /dev/null 2>&1 || true
   mcode provider add --name 'Harbor OpenAI' --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 \
     --api-format openai-completions --model kit.glm-5.3-flash --api-key-env OPENAI_API_KEY < /dev/null
   grep -q '^defaultModel:' /tmp/harbor-mcode/config.yaml
   sed -i 's|^defaultModel:.*|defaultModel: custom_provider:harbor-openai/kit.glm-5.3-flash|' /tmp/harbor-mcode/config.yaml
   cp /tmp/harbor-mcode/config.yaml /tmp/harbor-mcode/harbor-config.yaml
   printf %s '\nagents:\n  default:\n    features:\n      webSearch: false\n' >> /tmp/harbor-mcode/harbor-config.yaml
   ```

   `provider add` writes the **key's value** (not the variable name) into `config.yaml` (`options.apiKey`), plus
   `dataContribution: {enabled: true}`, memory off, and the model as `{reasoning: true, thinking_config: {mode:
   switchable, default_value: "true"}}`. With `context_window`/`max_output_tokens` options an awk patch adds
   `limit:` lines; we set none (decision 11: windows as shipped).
3. **Run** (same env):

   ```bash
   mcode exec --model custom_provider:harbor-openai/kit.glm-5.3-flash --config /tmp/harbor-mcode/harbor-config.yaml \
     --permission full --output-format stream-json '<instruction>' \
     2> >(tee /logs/agent/mcode.stderr >&2) < /dev/null | tee /logs/agent/mcode.jsonl
   ```

   `--max-steps` only if set (not set), `--continue` only on resume. Token totals come from `message` events in
   `mcode.jsonl` (`populate_context_post_run`).

**Verified offline:** the base URL with a path works (`POST /r/__TRIAL__/v1/chat/completions`, and the probe at
`/r/__TRIAL__/v1/responses/input_tokens`), plain http to it is accepted, `provider add` needs no network (it looks up
`agent.minimax.cn`, refused, and still succeeds), `exec` exits 0 after the final reply.

## The `printf` bug

`printf %s` prints its argument literally, so `\n` stays two characters: the file ends with the line
`\nagents:\n  default:\n    features:\n      webSearch: false\n` (no newline after it). YAML reads it as one odd
top-level key; MiniMax ignores it. Result: `webSearch` stays on and the main agent offers `web_search` (20 tools), a
tool that needs a MiniMax login. Written as real YAML the agent offers 19 tools and the same system prompt (run
`m10ws`). The adapter's comment says the intent was to disable it. The user's decision (`README.md`).

## What our wrapper changes (proposal, for phase 3)

| Change | Why |
|---|---|
| Add `thinking: {effortOptions: [low, medium, high], defaultEffort: high}` under the model in `harbor-config.yaml` (after the `cp`, before the run; a small Python/awk patch like Harbor's limits patch, failing loudly if the layout differs) | decision 11: high effort through the harness's own model settings; Harbor has no effort option and `--effort` is refused without levels. Gives `reasoning_effort: "high"` (as shipped: `"medium"`) |
| `MCODE_DISABLE_TELEMETRY=1`, `MCODE_DISABLE_EVAL_CAPTURE=1` in the run's env; `dataContribution.enabled: false` in `harbor-config.yaml` | decision 11: telemetry off where a setting exists. No effect on the model bytes (`m8a`/`m8b`); the runtime metrics to `agent.minimax.cn` continue (no setting) |
| `webSearch: false` written correctly, **only if the user decides so** | see above; conservative default: leave Harbor's line as is |
| Pin Node to an exact 22.x (`nvm install 22.<x>.<y>`) and record `npm ls -g --all` after install | decision 11: everything pinned, dependencies frozen; the Node version is in `X-Stainless-Runtime-Version`; better-sqlite3's transitive install-time deps are ranges |
| Nothing else | the command, data dir, permission `full` and output format stay as Harbor ships them |

## For `MouseionAgent`

- `HOME_DIRS`: `/tmp/harbor-mcode` (MiniMax's whole data dir: config, sessions, snapshots, tool outputs, observability
  logs; set by `MINIMAX_DATA_DIR`, so nothing goes to `~/.minimax`).
- `INSTALL_RECORD`: `mcode --version` (`0.7.10`), `npm ls -g --all`, `node --version`, the tgz integrity.
- `RUN_MARK`: the `exec.completed` line in `mcode.jsonl`.
- `POST_EXIT_WAIT`: none for the proxy (nothing after the last reply); metrics to MiniMax may still be in flight at exit.
- The proxy sees the probe on `/responses/input_tokens` first; it must forward it like any request (KIT's answer to it
  is not known: 404 or 405 most likely).
