# omp 19.2.1 under Harbor 0.27.0: our own wrapper

Harbor 0.27.0 has **no omp adapter** (`harbor/agents/installed/`: `pi.py` for pi, nothing for omp). omp keeps pi's
CLI shape (`-p/--print`, `--mode json`, `--model`, `--thinking`, `--session-dir`, `--no-session`) and pi's config
variable `PI_CODING_AGENT_DIR` (`packages/utils/src/dirs.ts`), so the natural base is Harbor's **`Pi`** adapter
(`pi.py`), as our pi wrapper did (`runs/2026-11-25-pi-rec1/mouseion_pi.py`). This file is the design for
`runs/<date>-omp-rec1/mouseion_omp.py` (phase 3, not written here); `harbor_ext/mouseion_base.py`'s `MouseionAgent`
supplies the trial URL, the install record, the home archive and the post-exit wait.

## What Harbor's `Pi` adapter does (0.27.0, for `-m openai/kit.glm-5.3-flash --ak reasoning_effort=high --ak model_api=openai-completions`)

1. Install: `curl`, nvm's Node, `npm install -g --ignore-scripts @earendil-works/pi-coding-agent@<v>`, `pi --version`.
2. Config `/tmp/harbor-pi-agent/models.json`: `{"providers":{"harbor-endpoint":{"baseUrl":…,"apiKey":"$OPENAI_API_KEY",
   "api":"openai-completions","models":[{"id":"kit.glm-5.3-flash","reasoning":true}]}}}` (plus `maxTokens`,
   `contextWindow` when given).
3. Run: `PI_CODING_AGENT_DIR=/tmp/harbor-pi-agent pi --print --mode json --session-dir /logs/agent/pi/sessions
   --provider harbor-endpoint --model kit.glm-5.3-flash --thinking high "$INSTRUCTION" </dev/null 2>&1 | grep -v
   '"type":"message_update"' | stdbuf -oL tee /logs/agent/pi.txt` (the task kept out of argv through a shell variable;
   piped on stdin for pi ≥ 0.47).
4. After the run: the session JSONL → ATIF trajectory.

## The wrapper: every change against that adapter, and why

Shape: `class MouseionOmp(MouseionAgent, Pi)`.

| # | Change | Why |
|---|---|---|
| 1 | **Install** the release binary instead of npm: `curl -fsSL -o /usr/local/bin/omp https://github.com/can1357/oh-my-pi/releases/download/v19.2.1/omp-linux-x64`, check sha256 `e8b937f9bf023baa147bdd300ad5421af0a6ef8b1f350c47a9a93d5fca94feca`, `chmod +x`; `omp --version` | the npm package `@oh-my-pi/pi-coding-agent` is TypeScript run by **Bun** (`bin: omp → src/cli.ts`); the binary is what the README's installer ships (Bun-compiled, Rust addon embedded and unpacked to `~/.omp/natives/19.2.1/` on first start). No Node needed. A `musl` binary exists for Alpine images |
| 2 | **Config** in YAML: `$PI_CODING_AGENT_DIR/models.yml` with `providers.kit: {baseUrl, api: openai-completions, apiKey: <env var name>, models: [{id, name, reasoning: true, contextWindow: 200000, maxTokens: 16384}]}` and `config.yml` `modelRoles: {default: kit/kit.glm-5.3-flash}` | omp reads `models.yml` (a `models.json` there is migrated to YAML on start, so pi's file would also work, but the migration is a side effect we don't want in the recording) |
| 3 | `contextWindow` 200000 and `maxTokens` 16384 explicitly | omp's defaults for an unknown custom model differ from pi's; the values enter `max_completion_tokens` and the compaction trigger. Same values as our pi runs |
| 4 | Provider id **`kit`** (not `harbor-endpoint`) | the provider id is part of the bytes: `- Model: kit/kit.glm-5.3-flash` in the system prompt's `<workstation>`. Any id works; it must be fixed and recorded |
| 5 | Command: `omp -p --mode json --model kit/kit.glm-5.3-flash --thinking high --session-dir /logs/agent/omp/sessions "$TASK" </dev/null` | same shape; `--thinking high` gives `reasoning_effort: "high"` |
| 6 | Env: `PI_CODING_AGENT_DIR=/tmp/harbor-omp-agent`, `HOME` unchanged, **`OMP_PROMPT_PERTURBATION=0`**, `PI_NO_TITLE` **unset** | perturbation is off by default but keyed by the install id if a catalog rule ever enables it; titles are part of what omp sends, so they stay on |
| 7 | `--mode json` output filter: keep pi's `grep -v '"type":"message_update"'` | same event stream lineage; to be checked against omp's JSON events in phase 3 |
| 8 | ATIF conversion: reuse pi's, or skip | omp's session JSONL is pi's lineage with more entry types (`model_usage`, prunes); a failed conversion must not fail the trial |
| 9 | `__TRIAL__` in `baseUrl` → the trial name | `MouseionAgent.trial_url` in the YAML writer |
| 10 | `HOME_DIRS = ("/tmp/harbor-omp-agent", "~/.omp")`, `INSTALL_RECORD = "omp --version; sha256sum $(command -v omp)"` | sessions, logs (`~/.omp/logs/omp.<date>.<pid>.log`), the native addon version |
| 11 | no `POST_EXIT_WAIT` | print mode waits for the session to go idle, then `dispose()` → `beginDispose()` **aborts** title generation in flight (`agent-session.ts` ~7121); nothing is sent after the process exits. A title/card request still open at the end is cut client-side, so the recording can hold a request whose reply nobody read: the replay must accept it |

Not used: `--no-title`, `--offline`, `--no-lsp`, `--tools` (each changes the bytes: tool list, prompt paragraphs or
side calls; the user decides whether the entry is "omp as shipped" or a trimmed omp; the conservative choice is as
shipped). `--auto-approve` is not needed in print mode (no approval prompts were seen in the captures).

## Things to check in phase 3 (offline)

- That `omp -p` with the task on stdin works (pi's adapter pipes it for pi ≥ 0.47); otherwise keep it as an argument.
- That the Terminal-Bench container's `os.release()` (the host kernel) is what goes into the prompt; it does, by
  construction, so the recording supplies it.
- Whether the container has `python3`, `git`, Chrome: the `eval` tool's description and the eval-prelude blocks in
  the system prompt depend on what omp finds at start (`prompt-assembly.md`).
- The catalog refresh hosts at start (`side-calls.md` §5) will be reachable from the container; they don't touch the
  model endpoint.

## Effort and endpoint

Both settable: `--thinking high` → `reasoning_effort: "high"`; `baseUrl` in `models.yml` → the proxy. Key: the
`apiKey` field names an environment variable (`MOUSEION_PROXY_KEY`), never the key itself.
