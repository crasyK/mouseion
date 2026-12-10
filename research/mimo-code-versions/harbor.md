# MiMo Code 0.1.17 under Harbor 0.27.0

Source: `harbor-0.27.0` wheel, `harbor/agents/installed/mimo.py` (Apache-2.0; it reuses `opencode.py`'s
`build_opencode_provider_config` and `resolve_opencode_provider_connection`). The config and commands below were
rendered by Harbor's own code offline (`MiMo(...)` with a stub exec; scratchpad `hprobe/probe_mimo*.py`), as for
OpenCode 2.2.7. Phase 3 (the wrapper file and run script) is not part of this research.

## What the adapter does

1. **Install** (`install()`): `curl`; then `curl -fsSL https://mimo.xiaomi.com/install | bash && export
   PATH="$HOME/.mimocode/bin:$PATH" && mimo --version`. The script (byte-identical to the repo's `install`, sha256
   `2251667c8b12091a…`, fetched 2026-11-26) asks Xiaomi's FDS (`mimocode.cnbj1.mi-fds.com`, Beijing) for
   `releases/latest` and downloads `mimocode-linux-x64[-baseline][-musl].tar.gz` from there into
   `$HOME/.mimocode/bin/mimo`. **Harbor's `version` is not passed**: the script installs whatever FDS calls latest that
   day (`--version X` would pin it; the adapter doesn't use it). From the homeserver the FDS host didn't answer within
   2 minutes.
2. **Config** `~/.config/mimocode/mimocode.json` (written by a shell command; `XDG_CONFIG_HOME` is not set, so `$HOME`):
   `build_opencode_provider_config(…, default_provider="mimo")` registers the model without a `limit`, sets
   `options.baseURL`, `options.apiKey: "{env:OPENAI_API_KEY}"` and `npm: "@ai-sdk/openai-compatible"` (from
   `--api-format openai_chat_completions`), then deep-merges `mimo_config` (`--ak mimo_config=…`). With
   `disable_web_search`, `permission.webfetch/websearch: deny`.
3. **Env:** `OPENAI_API_KEY` (from `--api-key-name`), `MIMOCODE_FAKE_VCS=git`, `XDG_DATA_HOME=/logs/agent/mimo/xdg-data`,
   `XDG_STATE_HOME=/logs/agent/mimo/xdg-state` (the session DB, memory files, built-in skills and logs land there).
4. **Run:** `export PATH="$HOME/.mimocode/bin:$PATH"; mimo --model=<provider>/<model> run --format=json [--variant V]
   --thinking --dangerously-skip-permissions -- '<task>' 2>&1 </dev/null | stdbuf -oL tee /logs/agent/mimo.txt`;
   afterwards the JSON events become an ATIF trajectory, and `error` events raise `NonZeroAgentExitCodeError`.
5. **Options:** `variant` (`--ak variant=high` → `--variant high`) and `mimo_config`. **`--ak reasoning_effort=high` is
   rejected** (`ValueError: Agent 'mimo' does not support reasoning_effort`).

## Three things that break or skew a run as the brief's `record-*.sh` would start it

1. **`-m openai/kit.glm-5.3-flash` crashes MiMo** before its first request (`TypeError: sdk.responses is not a
   function`: provider id `openai` forces the Responses API, which `@ai-sdk/openai-compatible` lacks; inherited from
   OpenCode 1.x, `provider/provider.ts:322-327`). Without `--api-format`, the package would be `@ai-sdk/openai` and
   MiMo would call `/responses`, which KIT doesn't serve (405). → use another provider id: **`-m kit/kit.glm-5.3-flash`**
   (rendered: `provider.kit`, same base URL, key and package).
2. **No effort without configured variants.** MiMo offers only the effort levels models.dev declares; for a model it
   doesn't know, `--variant high` does nothing (scenario `ms1`). → `--ak variant=high` plus
   `--ak 'mimo_config={"provider":{"kit":{"models":{"kit.glm-5.3-flash":{"variants":{"high":{"reasoningEffort":"high"}}}}}}}'`
   (rendered exactly as the driver's `Fms*` config: main requests carry `reasoning_effort: "high"`, the title and the
   checkpoint writer none). Alternative: `options: {reasoningEffort: "high"}` on the model (then the title and writer
   carry it too).
3. **Unpinned install from FDS.** → install the GitHub release asset instead, pinned by hash:
   `https://github.com/XiaomiMiMo/MiMo-Code/releases/download/v0.1.17/mimocode-linux-x64.tar.gz`, sha256
   `0e08c70e20a67995f0da7ed32af28a8f3621e7269213db6f29fd26cb64cd52b0` (checked: the archive holds one file, `mimo`,
   135,628,928 bytes), extracted to `$HOME/.mimocode/bin/mimo` as the script does (musl/baseline variants have their
   own assets and hashes, `README.md`). Or keep Harbor's script with `bash -s -- --version 0.1.17` (still FDS).

## The wrapper (`runs/…-mimo-rec1/mouseion_mimo.py`, to write in phase 3): every change and why

| # | Change | Why |
|---|---|---|
| 1 | `install()`: GitHub asset + `sha256sum -c`, into `$HOME/.mimocode/bin`; `mimo --version` | pins 0.1.17; avoids FDS (unpinned, slow from Europe) |
| 2 | record script: `-m kit/kit.glm-5.3-flash` (not `openai/…`) | the crash above |
| 3 | record script: `--ak variant=high --ak mimo_config=<variants overlay>` | effort, the only way through Harbor's options |
| 4 | Mixin: `__TRIAL__` in the config command; `INSTALL_RECORD = "mimo --version; sha256sum $HOME/.mimocode/bin/mimo"`; `HOME_DIRS = ("/logs/agent/mimo", "/root/.config/mimocode", "/root/.cache/mimocode")`; `RUN_MARK = "mimo --model="` | as every Mouseion wrapper |
| 5 | `POST_EXIT_WAIT`: none | the title goes out first; a checkpoint writer in flight keeps `mimo run` alive until it finishes (`Fms6-checkpoint`: writer requests after the main loop's last reply, process exited after them); analytics don't go through the proxy |

Everything else (env, command shape, `--dangerously-skip-permissions`, `--thinking`, ATIF) as Harbor's adapter.
`--dangerously-skip-permissions` also approves MiMo's extra `bash_delete` permission (`rm`, `git reset --hard`, …;
`Fms8-delete`).

## Traffic outside the proxy

`tracking.miui.com` analytics after every model call, tool call and agent request (session id, model id, tokens,
tool names; `side-calls.md` §3), `models.dev` at start, ripgrep from GitHub on first use. Switches:
`MIMOCODE_ENABLE_ANALYSIS=false`, `MIMOCODE_DISABLE_MODELS_FETCH=1`.

## For the user (decisions; the conservative option is taken)

1. **Provider id.** `openai/…` is impossible (crash). Taken: `kit` (also proposed for Kilo, `../kilo-versions/harbor.md`).
2. **Effort.** Taken: Harbor's `variant` + a `variants` overlay (effort on main requests only, like OpenCode's small
   requests). Option: the model's `options.reasoningEffort` (effort on every request incl. title and writer).
3. **Install source.** Taken: GitHub release asset pinned by sha256 (a change against the adapter, but the only way to
   get 0.1.17 for sure). Option: Harbor's script with `--version 0.1.17` (FDS).
4. **Analytics.** Taken: as shipped (on); the payloads carry our session ids and model id to Xiaomi. Recommendation:
   `MIMOCODE_ENABLE_ANALYSIS=false` (no effect on the model wire).
5. **The window and the checkpoint writer.** As shipped MiMo assumes 1M tokens and writes a checkpoint every 50k
   (side requests through the proxy, concurrent with the main loop). Options: leave it (taken: it is MiMo's core
   behaviour), set KIT's real `limit` (thresholds every 20 % of it, rebuild at 90 %), or
   `MIMOCODE_DISABLE_CHECKPOINT=1` (falls back to plain compaction; changes the system prompt).
6. **`max_tokens: 128000`.** MiMo asks for 128k output tokens for an unknown model; if KIT rejects that for GLM-5.3-Flash,
   every request fails. Check in the smoke; the fix would be `limit.output` in the overlay.
7. **`USE_RESTRICTIONS.md`** (`README.md` § License): worth a read before publishing anything built from MiMo.

## Not verified

The GitHub-asset install inside a task image (glibc vs musl detection), `mimo --version`'s output for Harbor's version
parse, whether FDS is reachable from the gaming PC, KIT's answer to `max_tokens: 128000`.
