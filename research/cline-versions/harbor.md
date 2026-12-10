# Cline CLI 3.0.75 under Harbor 0.27.0

Source: `harbor/agents/installed/cline/cline.py` (sha256 `af4fe3562a477fe6bf57f2c86177a54dfe48ca9fbdb203e983941692455e7ed2`),
`cline/trajectory.py`; commands printed by `drivers/harbor_cmd.py` (stand-in environment, nothing executed) with
`model_name=openai/kit.glm-5.3-flash`, `reasoning_effort=high`, `cline_version=3.0.75`, no base URL.

## 1. What the adapter does

| Step | Command / effect |
|---|---|
| install (root) | `git curl unzip ca-certificates` via apt if missing |
| install | Node 22 via nvm if no Node ≥ 22; `npm install -g cline@<cline_version>` (**default `cline@nightly`**); smoke test `cline --version`, on failure a **source build** with Bun from `github.com/cline/cline` `main` (`bun install`, `bun run build:sdk`, a shim running `apps/cli/src/index.ts`) |
| run, setup | `mkdir -p /logs/agent ~/.cline/data && echo '{"welcomeViewCompleted": true, "isNewUser": false}' > ~/.cline/data/globalState.json` (+ skills, MCP, plugins when given) |
| run, env | `PROVIDER=<provider>`, `API_KEY=<key>`, `MODELID=<model>`, `CLINE_WRITE_PROMPT_ARTIFACTS=1`, `CLINE_PROMPT_ARTIFACT_DIR=/logs/agent` |
| run, command | `cline -P <provider> -k "$API_KEY" -m "$MODELID" --json --yolo [--thinking <effort>] [-t <s>] [--max-consecutive-mistakes <n>] -- '<task, stripped, shell-quoted>' < /dev/null 2>&1 \| stdbuf -oL tee /logs/agent/cline.txt; echo "__CLINE_EXIT=<status>"` |
| cleanup | copy the newest `~/.cline/data/sessions/*/` to `/logs/agent/sessions/`; ATIF from `<id>.messages.json` |

- **Model name:** `provider/model` or the legacy `provider:model`; the provider is passed as `-P` (with `google` →
  `gemini`, `vercel` → `vercel-ai-gateway`).
- **Effort:** `reasoning_effort` (or `thinking`) ∈ `none|low|medium|high|xhigh` → `--thinking`.
- **No base URL:** `MODEL_CONNECTION` has `base_url_destination_names={"default": None}`; Harbor refuses
  `--base-url` for `cline-cli` ("Agent 'cline-cli' does not support base_url", checked).
- `--max-consecutive-mistakes` in Harbor's help: the 3.0.75 CLI's flag is `--retries` (not checked whether the old name is
  still accepted; unused here).

## 2. What our wrapper must change, and why

| Change | Why |
|---|---|
| `cline_version=3.0.75` (`--ak cline_version=3.0.75` / `cline-version`) | Harbor installs `cline@nightly` otherwise |
| provider **`openai-compatible`**, and before the run `cline auth -p openai-compatible -k "$API_KEY" -m "$MODELID" -b "<proxy base URL with __TRIAL__>"` (writes `~/.cline/data/settings/providers.json`; no request) | `-P openai` selects the Responses API at api.openai.com; the adapter has no base-URL route. The run command's `-P openai-compatible -k … -m …` keep the stored base URL (captured) |
| keep `--thinking high` from `reasoning_effort=high` | the adapter's own effort route; sends `"reasoning_effort":"high"` |
| `CLINE_NO_AUTO_UPDATE=1` in the run env (recommended, see README) | the npm-installed CLI checks the registry at start and self-updates after the run |
| no source-build fallback (fail instead) | the fallback builds `main`, not 3.0.75 |
| `HOME_DIRS = ("/root/.cline",)` | sessions, `sessions.db`, logs, settings, feature-flag cache |
| `INSTALL_RECORD = "cline --version; npm ls -g cline; ls -l $(npm root -g)/cline/node_modules/@cline 2>/dev/null"` | which binary and SDK packages ran |
| `POST_EXIT_WAIT`: none | nothing is sent after the last reply |

With these the adapter can be pointed at the proxy (through `cline auth -b`) and can set the effort; no proxy changes
are needed (Chat Completions, `Authorization: Bearer`).

## 3. Version pinning

`npm install -g cline@3.0.75` pulls `@cline/cli-linux-x64@3.0.75` (the binary) and the SDK packages 0.2.1 (unused by
the binary, which bundles its own copy). The wrapper `bin/cline` caches the binary at `bin/.cline` in postinstall
(`postinstall.mjs`); Harbor's install runs scripts, so the cache is made.
