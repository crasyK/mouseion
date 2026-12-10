# Harbor 0.27.0 and Kimi Code 2.2.0

Source: the `harbor==0.27.0` wheel (Apache-2.0), `harbor/agents/installed/kimi_code.py` (404 lines; unpacked copy in
the 2026-11-25 scratchpad, `hermes-r/harbor-0.27.0-x/`), `node_install.py`; the board's subclass `HFKimiCode`
(`hlb/harbor_ext/agents.py`) and `harness_settings.json` for contrast. Nothing was run under Harbor.

## 1. Install

As root: on Alpine `apk add nodejs npm` if missing, else make sure `curl` exists (apt/dnf/yum). As the agent:

```bash
set -euo pipefail
<nvm v0.40.2 + Node 22 snippet, skipped on Alpine>
mkdir -p "$HOME/.local"
npm install --global --prefix "$HOME/.local" @moonshot-ai/kimi-code@<version>
if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh"; fi; export PATH="$HOME/.local/bin:$PATH"; kimi --version
```

`<version>` from `--ak version=2.2.0`. The package needs `node >=22.19.0`; npm resolves its two runtime dependencies
(`ws ^8.18.0`, `qrcode ^1.5.4`) at install time (not pinned by the tarball). `postinstall` only renames an old Python
`kimi` shim (no network). The board's `HFKimiCode` always installs Node 22 with nvm (Harbor's Alpine path gave too old
a Node).

## 2. Model connection

`-m openai/<m> --base-url <url>` gives `KIMI_MODEL_PROVIDER_TYPE=openai`, `KIMI_MODEL_BASE_URL=<url>`,
`KIMI_MODEL_API_KEY`, `KIMI_MODEL_NAME=<m>` (Chat Completions). `anthropic/…` would select the Messages client.

## 3. Run

```bash
<node path setup>; kimi_code_instruction_<hex>="$KIMI_CODE_INSTRUCTION_<HEX>"; unset KIMI_CODE_INSTRUCTION_<HEX>; \
kimi [--continue ][--skills-dir <dir> ]--prompt "$kimi_code_instruction_<hex>" --output-format stream-json </dev/null 2>&1 \
  | tee /logs/agent/kimi-code.txt
```

- Env: the model connection plus `KIMI_CODE_HOME=/logs/agent/.kimi-code`, `KIMI_DISABLE_TELEMETRY=true`,
  `KIMI_CODE_NO_AUTO_UPDATE=true`, `NO_COLOR=true`. The task travels through an env var, so it arrives verbatim.
- MCP servers, if any, are written to `$KIMI_CODE_HOME/mcp.json`.
- Capabilities: `base_url`, `atif`, `resume`, `skills`, `mcp_servers`; **not `reasoning_effort`** and no native config:
  `harbor run --effort high` is refused, and nothing writes `config.toml`.
- `--output-format stream-json` prints JSON events; the ATIF comes from them and from the session under
  `KIMI_CODE_HOME` (`kimi_code_trajectory.py`). Since `KIMI_CODE_HOME` is under `/logs/agent`, sessions and logs are
  already in the trial's logs.

## 4. What the board changed (`HFKimiCode`)

Writes `$KIMI_CODE_HOME/config.toml`: `[thinking]\nenabled = true\neffort = "<effort>"\n` before Harbor's run (its
docstring: `KIMI_MODEL_THINKING_EFFORT` alone leaves thinking off; the first call carries no effort, later ones fall
back to "medium"; confirmed offline). Env via its wiring: `KIMI_MODEL_MAX_CONTEXT_SIZE` (the model's window, from
2026-11-07; 1,000,000 before), `KIMI_MODEL_CAPABILITIES` (`thinking` only on some runs, `image_in,thinking` on others;
the trial checked here had 26 tools, so image input on), `KIMI_MODEL_MAX_OUTPUT_SIZE` on strict routes for a while.

## 5. What Mouseion's wrapper must change, and why

| Change | Why |
|---|---|
| Base URL `http://192.0.2.1:8788/r/__TRIAL__/v1` through `MouseionAgent` (`KIMI_MODEL_BASE_URL` in the env; the mixin rewrites env values) | one recording per trial |
| **Effort high:** before the run, `mkdir -p "$KIMI_CODE_HOME" && printf '[thinking]\nenabled = true\neffort = "high"\n' > "$KIMI_CODE_HOME/config.toml"` (as `HFKimiCode`), in the wrapper's `run` | Harbor has no way to set it; env alone does not enable thinking |
| **Keep** `KIMI_MODEL_MAX_CONTEXT_SIZE`, `KIMI_MODEL_CAPABILITIES`, `KIMI_MODEL_MAX_OUTPUT_SIZE` unset | as shipped: window 262,144 (compaction at 212,144), 26 tools with `ReadMediaFile`, no `max_tokens`. Setting the window to KIT's is the user's choice (README) |
| `HOME_DIRS = ("/logs/agent/.kimi-code",)` (already in the logs; the tarball keeps a copy) | sessions, `wire.jsonl` (Kimi's own record of every request's inputs) |
| `INSTALL_RECORD = 'export PATH="$HOME/.local/bin:$PATH"; . "$HOME/.nvm/nvm.sh" 2>/dev/null; kimi --version; npm ls --global --prefix "$HOME/.local"'` | what was installed, including the resolved `ws`/`qrcode` |
| `RUN_MARK = "--output-format stream-json"`, no `POST_EXIT_WAIT` | nothing follows the last reply |

The recording proxy sees every request (all go to `<base>/chat/completions`). Kimi's own `wire.jsonl` holds the
`think` parts with their `reasoningKey`, the raw argument texts and each tool result's `durationMs`: the inputs a
replay needs that the request bodies alone also carry.
