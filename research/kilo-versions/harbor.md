# Kilo CLI 7.8.32 under Harbor 0.27.0: our own wrapper

Harbor 0.27.0 has **no Kilo adapter** (`harbor/agents/installed/`: `opencode.py` for OpenCode 1.x, `opencode_v2.py`
for 2.x, `mimo.py`; no `kilo*`). Kilo is an OpenCode 1.x descendant with the same CLI shape and the same `--format
json` event stream (`step_start`, `text`, `reasoning`, `tool_use`, `step_finish`, `error`; checked in the driver's
`stdout.txt`), so the natural base is Harbor's legacy **`OpenCode`** adapter (`opencode.py`): its ATIF conversion,
skills/MCP registration and error check work unchanged. This file is the design for
`runs/2026-11-26-kilo-rec1/mouseion_kilo.py` (phase 3, not written here). Harbor's code was read, and its
`OpenCode`/`MiMo` config and commands were rendered offline (`build_opencode_provider_config`, `run()` with a stub
exec), as for OpenCode 2.2.7.

## What Harbor's `OpenCode` adapter does (rendered for `-m openai/kit.glm-5.3-flash … --ak reasoning_effort=high`)

1. Install: coreutils, curl, bash, nodejs/npm; nvm's Node; `npm i -g opencode-ai@<version>`; `opencode --version`.
2. Config `~/.config/opencode/opencode.json`: `{"provider":{"openai":{"models":{"kit.glm-5.3-flash":{}},
   "options":{"baseURL":"…/r/__TRIAL__/v1","apiKey":"{env:OPENAI_API_KEY}"},"npm":"@ai-sdk/openai-compatible"}}}`.
3. Env: `OPENAI_API_KEY`, `OPENCODE_FAKE_VCS=git`, `XDG_DATA_HOME=/logs/agent/opencode/xdg-data`, `XDG_STATE_HOME=…`.
4. Run: `opencode --model=openai/kit.glm-5.3-flash run --format=json --variant high --thinking
   --dangerously-skip-permissions -- '<task>' 2>&1 </dev/null | stdbuf -oL tee /logs/agent/opencode.txt`.

Note: this exact command **crashes OpenCode 1.18.26** before its first request (`sdk.responses is not a function`:
provider id `openai` forces the Responses API, which the openai-compatible package lacks; driver, `run-oc1.sh …
openai`). Kilo fixed that path (it sends Chat Completions for `openai` + openai-compatible).

## The wrapper: every change against that adapter, and why

Shape: `class MouseionKilo(MouseionAgent, OpenCode)`, as `runs/2026-11-26-opencode-rec1/mouseion_opencode.py`
subclasses `OpenCodeV2`. The adapter writes its config and runs OpenCode through shell commands, so most changes fit
the mixin's `edit_command` hook (config path, binary name), with the env names (`KILO_FAKE_VCS`, `XDG_*` under `/logs/agent/kilo`) renamed in an `exec_as_agent` override and an `install()` override; Harbor's provider
config builder is reused as is.

| # | Change | Why |
|---|---|---|
| 1 | Install `npm i -g @kilocode/cli@7.8.32` (same Node handling); version check `kilo --version` | the package and binary are Kilo's (`bin: kilo, kilocode`; the wrapper's postinstall picks `@kilocode/cli-linux-x64[-musl/-baseline]`) |
| 2 | Config at **`~/.config/kilo/kilo.json`** (Kilo reads `kilo.json[c]`, then `opencode.json[c]` in `$XDG_CONFIG_HOME/kilo/`) | Kilo's config dir |
| 3 | Provider id **`kit`** (`-m kit/kit.glm-5.3-flash`, Harbor's `build_opencode_provider_config` then writes `provider.kit` with the base URL, the key as `{env:MOUSEION_PROXY_KEY}` and `npm: @ai-sdk/openai-compatible`) | a custom id is Kilo's documented path for an OpenAI-compatible endpoint (kilo.ai/docs/providers/openai-compatible); `openai` would mark the endpoint as OpenAI (`store: false`, no `max_tokens`). Decision below |
| 4 | Model entry **`{"reasoning": true}`** (overlay) and **`--variant high`** | without `reasoning: true` Kilo defines no variants for a config-only model and `--variant high` is silently ignored: no `reasoning_effort` at all (scenario `ks1`). With it every main request carries `reasoning_effort: "high"`, the title `"none"` |
| 5 | Env `KILO_FAKE_VCS=git` (in place of `OPENCODE_FAKE_VCS`), `XDG_DATA_HOME=/logs/agent/kilo/xdg-data`, `XDG_STATE_HOME=/logs/agent/kilo/xdg-state` | Harbor's practice for the family (session DB and logs land in the trial's logs). With it the prompt says `Is directory a git repo: yes` for a plain `/app` (root stays `/`); decision below |
| 6 | Command `kilo run --model=kit/kit.glm-5.3-flash --variant high --format=json --thinking --auto -- '<task>' 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/kilo.txt` | Kilo documents `--auto` for headless runs ("auto-approve permissions that are not explicitly denied"); `--dangerously-skip-permissions` is hidden in Kilo and takes another code path (no headless tracking, `run.ts`). The driver used `--auto`; the flag order otherwise as Harbor's (`--variant` from `build_cli_flags`) |
| 7 | Mixin (`harbor_ext/mouseion_base.py`): `__TRIAL__` → trial name; `INSTALL_RECORD = "kilo --version; npm ls -g @kilocode/cli"`; `HOME_DIRS = ("/logs/agent/kilo", "/root/.config/kilo", "/root/.cache/kilo")`; `RUN_MARK = "kilo run"` | as every Mouseion wrapper |
| 8 | `POST_EXIT_WAIT`: none | the only request after the last reply is the title, and Kilo itself abandons it ~1.5 s later when `kilo run` exits (`side-calls.md` §1); no child process outlives `kilo run`, so there is no condition to wait for |

Harbor's options keep working: `--ak reasoning_effort=high` maps to `--variant high` (the base adapter's option), so
the effort is set the Harbor way once the model entry has `reasoning: true`.

## Endpoint, effort, recording id

- **Endpoint:** `--base-url http://192.0.2.1:8788/r/__TRIAL__/v1` reaches `provider.kit.options.baseURL` inside
  the config command; the mixin's command rewrite fills in the trial.
- **Key:** `--api-key-name MOUSEION_PROXY_KEY`, `apiKey: "{env:MOUSEION_PROXY_KEY}"`.
- **Effort:** `--ak reasoning_effort=high` + `reasoning: true` (change 4).

## Traffic outside the proxy (not recorded, but leaves the container)

PostHog telemetry (`CLI Start`), `ai-gateway.kilo.ai` model list, `models.dev`, a ripgrep download from GitHub
(`side-calls.md`). Switches: `KILO_TELEMETRY_LEVEL=off`, `KILO_DISABLE_MODELS_FETCH=1`; ripgrep can be preinstalled.
None changes the model requests.

## For the user (decisions; the conservative option is taken)

1. **Provider id.** (a) `kit` (taken: Kilo's documented custom-provider path; requests get `max_tokens: 32000`, no
   `store`); (b) `openai` as the OpenCode 2.2.7 rec1 did (Kilo then sends `store: false` and no output limit).
   Recommendation: (a), and the same id for MiMo, where `openai` is impossible (`../mimo-code-versions/harbor.md`).
2. **`KILO_FAKE_VCS=git`.** Harbor sets the family's fake-VCS flag for OpenCode and MiMo; it flips the prompt's git
   line to `yes` in a plain `/app`. Taken: set it (mirrors Harbor). Option: leave it unset (the prompt says `no`).
3. **Telemetry and catalogs.** Taken: as shipped (on). Option: `KILO_TELEMETRY_LEVEL=off` and
   `KILO_DISABLE_MODELS_FETCH=1` (no effect on the model wire; keeps our runs out of Kilo's analytics). My
   recommendation: off, since the bytes we record don't change.
4. **The window.** As shipped Kilo never compacts (unknown model → context 0). Option: register KIT's real limits in
   the model entry (`limit: {context, output}`), which also changes `max_tokens`. Taken: as shipped.
5. **Version.** 7.8.32 (latest stable on 2026-11-26); the `kilo-v2` npm channel (`0.0.0-v2-239`) looks like a
   different line and was not examined.

## Not verified

The install on a task image (npm, platform package, musl), `kilo --version`'s output format for Harbor's version
parse, the gateway and PostHog behaviour without network, and the ATIF conversion on Kilo's events (same types;
`opencode.py`'s parser not run on them).
