# Goose 1.61.1 under Harbor 0.27.0: the `goose` adapter and what our wrapper must change

Harbor 0.27.0 has an adapter, `harbor/agents/installed/goose.py` (`Goose`). What it does, rendered for `-m
openai/kit.glm-5.3-flash --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 --ak reasoning_effort=high`:

1. **Install:** `curl`, `bzip2`, `libxcb`, `libgomp`; `curl -fsSL https://github.com/block/goose/releases/download/
   <version|stable>/download_cli.sh | bash` with `GOOSE_DISABLE_KEYRING=true CONFIGURE=false`; `goose --version`.
2. **Configure:** `~/.config/goose/config.yaml` = `GOOSE_MODEL: ${GOOSE_MODEL}`, `GOOSE_PROVIDER: ${GOOSE_PROVIDER}`
   (literal placeholders; the env supplies the values), extensions `developer` (builtin, timeout 300), `todo`
   (platform), `summon` (platform), all enabled.
3. **Run:** writes `~/runtime-recipe.yaml` (`yaml.dump` of `{version, title: runtime-task, description, instructions:
   "You are given a task …", prompt: <instruction>, extensions: [developer builtin, todo platform]}`), then
   `export PATH="$HOME/.local/bin:$PATH" && goose run --recipe ~/runtime-recipe.yaml --output-format stream-json 2>&1 |
   stdbuf -oL tee /logs/agent/goose.txt` with env `OPENAI_API_KEY`, **`OPENAI_HOST=<the base URL as given>`**,
   `GOOSE_MODEL=kit.glm-5.3-flash`, `GOOSE_PROVIDER=openai`, `GOOSE_THINKING_EFFORT=high`, `XDG_DATA_HOME=/logs/agent/
   goose/xdg-data`, `XDG_STATE_HOME=…/xdg-state`.
4. After the run: the stream-json → ATIF.

## Two problems for a recording run

1. **Doubled `/v1`.** Goose builds the URL as `OPENAI_HOST` + `OPENAI_BASE_PATH` (default `v1/chat/completions`).
   With `OPENAI_HOST=http://…/r/<trial>/v1` every request goes to `…/r/<trial>/v1/v1/chat/completions` and the probe to
   `…/v1/v1/models` (run `g1`). The proxy forwards the path to KIT, which would 404. (Harbor's adapter is written for a
   host without a path.)
2. **No effort.** `GOOSE_THINKING_EFFORT=high` has no effect for `kit.glm-5.3-flash`: Goose sends `reasoning_effort`
   only for models its bundled registry treats as OpenAI reasoning models (`request-assembly.md`), so KIT's default
   effort applies.

## The wrapper (`runs/<date>-goose-rec1/mouseion_goose.py`, phase 3): changes and why

Shape: `class MouseionGoose(MouseionAgent, Goose)`.

| # | Change | Why |
|---|---|---|
| 1 | `OPENAI_HOST` = the base URL with a trailing `/v1` removed (in `exec_as_agent`'s env, after `__TRIAL__` is replaced) | problem 1; `OPENAI_BASE_PATH` stays default, so the path is `/r/<trial>/v1/chat/completions` (run `s1`) |
| 2 | Install the pinned release: `download_cli.sh` from `github.com/aaif-goose/goose/releases/download/v1.61.1/` (or the archive directly, sha256 `f578c764…c4264b`) | Harbor's default is `stable`, which moves; the repo moved from `block/` (redirect) |
| 3 | **Effort (the user's decision):** (a) leave it (no `reasoning_effort`, as Harbor runs Goose) or (b) write `~/.config/goose/custom_providers/kit.json` = `{"name":"kit","engine":"openai","display_name":"KIT","api_key_env":"KIT_API_KEY","base_url":"http://…/r/<trial>","models":[{"name":"kit.glm-5.3-flash","context_limit":200000,"request_params":{"reasoning_effort":"high"}}],"supports_streaming":true}` and run with `GOOSE_PROVIDER=kit` | (b) sends `"reasoning_effort":"high"` as the body's last key, with system prompt and tools unchanged (run `p3`); it also drops the `/models` probe and sets the context limit explicitly |
| 4 | `GOOSE_CONTEXT_LIMIT=200000` (option a) | the same window as the other entries' runs; without it Goose probes `/models` and uses what it finds or its registry |
| 5 | `GOOSE_TELEMETRY_OFF=1` | telemetry is opt-in anyway; makes it explicit |
| 6 | `HOME_DIRS = ("~/.config/goose", "/logs/agent/goose")`, `INSTALL_RECORD = "goose --version; sha256sum $(command -v goose)"` | config, sessions DB |
| 7 | No `POST_EXIT_WAIT` | nothing is sent after the final answer |

Unchanged: the recipe (its `instructions` become part of the system prompt), the extensions in `config.yaml`, the
stream-json output and ATIF conversion.
