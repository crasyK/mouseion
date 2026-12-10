# OpenCode 2.2.7 under Harbor 0.27.0

Source: `harbor-0.27.0` wheel (`harbor/agents/installed/opencode_v2.py`, `opencode.py`, `base.py`, `options.py`,
`node_install.py`), Apache-2.0. The config and commands below were rendered by Harbor's own code, offline
(`OpenCodeV2._native_config()` and `run()` with a stub exec, in a scratch venv; no environment, no harness).

## Which adapter

| Agent name | Class | Installs | Command |
|---|---|---|---|
| `opencode` | `OpenCode` | `npm i -g opencode-ai@<v>` (1.x) | `opencode --model=… run --format=json --thinking --dangerously-skip-permissions -- <task>` |
| **`opencode-v2`** | `OpenCodeV2(OpenCode)` | `npm install --prefix "$HOME/.harbor/agents/opencode-v2" @opencode/cli@<v>` (2.x; Node via nvm, or the image's on musl) | below |

Only `opencode-v2` installs 2.x (its `version` must match `2.x.y`). Mouseion's wrapper subclasses it.

## What it does (2.2.7, `-m openai/kit.glm-5.3-flash --base-url <url> --api-key-name MOUSEION_PROXY_KEY
## --api-format openai_chat_completions --ak version=2.2.7 --ak reasoning_effort=high`)

1. **Install**: coreutils (for `stdbuf`), curl, bash, nodejs/npm; nvm's Node; `npm install --prefix
   ~/.harbor/agents/opencode-v2 --no-audit --no-fund @opencode/cli@2.2.7`; `<bin> --version` (the wrapper's
   postinstall picks the native platform package). `configure()` finds the binary
   (`~/.harbor/agents/opencode-v2/node_modules/.bin/opencode`) and checks the version.
2. **Config** written to `/logs/agent/opencode-v2/xdg-config/opencode/opencode.json` by a shell command:

   ```json
   {"providers": {"openai": {"models": {"kit.glm-5.3-flash": {}},
     "settings": {"baseURL": "http://192.0.2.1:8788/r/__TRIAL__/v1", "apiKey": "{env:OPENAI_API_KEY}"},
     "package": "@opencode/ai/providers/openai-compatible"}}}
   ```

   (`build_opencode_provider_config`: the model registered without `limit`; `--api-format` sets the package; the key
   goes in as `OPENAI_API_KEY` from `MOUSEION_PROXY_KEY`.) `disable_web_search` defaults to `false`, so no
   `policies` entry and the web tools stay.
3. **Environment**: `OPENAI_API_KEY`, `OPENCODE_FAKE_VCS=git`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME` under
   `/logs/agent/opencode-v2/` (so the session database `xdg-data/opencode/opencode.db`, OpenCode's log and the shell
   output files land in the trial's logs).
4. **Run**:

   ```
   set -o pipefail; <bin> run --standalone --model='openai/kit.glm-5.3-flash#high' --format=json --thinking --auto \
     -- '<task>' 2>&1 </dev/null | stdbuf -oL tee /logs/agent/opencode-v2.txt
   ```

   `--standalone` spawns `opencode serve --stdio --port 0` (the session runs there); `#high` selects the `high`
   variant (`reasoning_effort: "high"`); `--auto` approves permission requests once; `--thinking` only prints
   reasoning. Afterwards the adapter turns the JSON events into an ATIF trajectory and raises on `error` events.

## What the provider id `openai` does (no adapter setting changes it)

`-m openai/…` names the provider `openai` in OpenCode, so OpenCode's built-in OpenAI plugin and the catalog's OpenAI
entry apply, although the package is `openai-compatible` and the base URL is ours:

- no output limit in main and compaction requests (`plugin/provider/openai.ts:322-329`);
- `store: false` in every request;
- call ids cut to 40 characters (no effect on KIT's 30-character ids);
- the title's first attempt uses the catalog's small OpenAI model (`gpt-6-luna` in the bundled snapshot) at `none`,
  which KIT won't serve; OpenCode then asks again with GLM (`side-calls.md` §1);
- the model is unknown to the catalog, so OpenCode assumes a 200,000-token window and 32,000 output: compaction at
  170,000 estimated tokens.

The board's adapter (2.2.6) used provider `huggingface` with an explicit `limit` (1,048,576 / 131,072) and
`settings.reasoningEffort` instead of a variant, so its requests carry `max_completion_tokens` and no `store`.

## Endpoint, effort, recording id

- **Endpoint:** `--base-url` reaches `settings.baseURL`, a string inside the config command, so the mixin's command
  rewrite turns `__TRIAL__` into the trial's name (checked offline: `…/r/fix-git__abc123/v1`).
- **Effort:** Harbor's own option `reasoning_effort` → `#high`. No wrapper change.
- **Key:** `--api-key-name MOUSEION_PROXY_KEY`, as for Hermes.

## What can race Harbor's teardown

Nothing is sent after the last reply on purpose. The title goes out at the start; compaction runs before requests;
background summaries and warming pings are off (`side-calls.md` §4). `opencode run` exits once the session is idle;
the server child loses its stdin lease and shuts down (SIGTERM, a forced kill after 3 s), cancelling anything in
flight. The wrapper's `POST_EXIT_WAIT` therefore waits for a condition, the server process gone (a `/proc` scan for
`serve --stdio --port 0`, at most 30 s), so Harbor's teardown never cuts OpenCode's own shutdown; it adds no request.

## What the wrapper changes (runs/2026-11-26-opencode-rec1/mouseion_opencode.py)

1. `__TRIAL__` → the trial's name (mixin).
2. After the run: installed versions to `/logs/agent/install.txt`, `/tmp/opencode` to `/logs/agent/home.tgz` (mixin).
3. `POST_EXIT_WAIT` as above, keeping OpenCode's exit status.

Nothing else: same install, config, environment and command as Harbor's adapter.

## Not verified

- The install on a task image (nvm, the platform package's postinstall); the version string `opencode --version`
  prints (Harbor's `parse_version` accepts `2.2.7`, `v2.2.7` or `opencode 2.2.7`).
- Whether a Terminal-Bench image has `rg` (else the first glob/grep downloads it from github.com).
- The live catalog's effect in the container (`side-calls.md` §3).
