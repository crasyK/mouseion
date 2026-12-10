# Continue CLI 1.5.47 under Harbor 0.27.0: our own wrapper

Harbor 0.27.0 has **no adapter** for Continue (`harbor/agents/installed/` has none; the survey's "Harbor adapter: no").
So the recording run needs a wrapper written from scratch, `mouseion_continue.py`, subclassing
`harbor_ext/mouseion_base.py`'s `MouseionAgent` and Harbor's `BaseInstalledAgent` (as planned for Kilo, omp, dsh).
Decisions 10–12 applied; "what Harbor runs" has no answer here, so the wrapper follows Harbor's conventions for the
other Node agents (Qwen Code, OpenCode: Node 22 through nvm, auto-approve, instruction as the prompt argument).

## 1. Install (proposal)

As root: `curl`, `ca-certificates`, `git` (the system prompt asks `git` for repo state; without it the prompt says
"Is directory a git repo: false" even in a repository). Then as the agent user:

```bash
set -euo pipefail
<Harbor's nvm_node_install_snippet with "nvm install 22.23.1">        # Node on the wire: x-stainless-runtime-version
mkdir -p $HOME/.mouseion-cn && cd $HOME/.mouseion-cn
printf '%s' <b64 package.json> | base64 -d > package.json            # {"dependencies":{"@continuedev/cli":"1.5.47"}}
printf '%s' <b64 package-lock.json> | base64 -d > package-lock.json   # recorded 2026-11-26, integrity hashes incl. the tarball's sha512
npm ci --ignore-scripts --no-audit --no-fund
ln -sf $HOME/.mouseion-cn/node_modules/.bin/cn $HOME/.local/bin/cn && cn --version
```

`npm ci` against a lockfile freezes the four runtime dependencies (decision 11) and checks the tarball's integrity
(`sha512-gtpewV3R…ULDFw==`); `--ignore-scripts` because the package's `prepare` script is a monorepo build. The
lockfile is produced once from the install recorded here (`npm install --ignore-scripts @continuedev/cli@1.5.47`:
fdir 6.5.0, find-up 8.0.0, fzf 0.5.2, js-yaml 4.3.2, optional sharp 0.33.5).

## 2. Config (written by a shell command, so the mixin's `__TRIAL__` rewrite covers the URL)

`$HOME/.mouseion-cn/config.yaml`:

```yaml
name: Mouseion KIT
version: 1.0.0
schema: v1
models:
  - name: kit.glm-5.3-flash
    provider: openai
    model: kit.glm-5.3-flash
    apiBase: http://192.0.2.1:8788/r/__TRIAL__/v1
    apiKey: ${{ secrets.MOUSEION_PROXY_KEY }}
    roles:
      - chat
    requestOptions:
      extraBodyProperties:
        reasoning_effort: high
```

- `provider: openai` with `apiBase`: the OpenAI adapter, Chat Completions (the Responses API is used only for
  `api.openai.com`).
- `model` from Harbor's `-m openai/kit.glm-5.3-flash` (provider prefix dropped). `name` is only a label (it decides
  `Edit` vs `MultiEdit` together with `model`; neither matches the capable-model patterns).
- **Key:** never written to the file; `${{ secrets.MOUSEION_PROXY_KEY }}` resolves from the process environment first
  (checked offline: `authorization: Bearer <value>`, no hub call).
- **Effort (decision 11):** Continue has no effort setting for OpenAI-compatible chat models; the model's own
  `requestOptions.extraBodyProperties` puts `"reasoning_effort":"high"` last in every body (checked offline). "For the
  user" 2 in `README.md`.
- **Window and output limit as shipped (decision 11):** no `contextLength`, no `maxTokens` → 200,000-token window,
  no `max_tokens` on the wire, compaction at ~121k.
- No `rules`, no `mcpServers`, no hub `uses:` blocks (any of those would call the hub).

## 3. Run

Environment: `MOUSEION_PROXY_KEY=<key>`, `CONTINUE_CLI_ENABLE_TELEMETRY=0` (decision 11: telemetry off where a setting
exists; OTel would be off anyway without `OTEL_*`). Not set: `CONTINUE_CLI_DISABLE_COMMIT_SIGNATURE` (it would change
the prompt), `CONTINUE_GLOBAL_DIR` (default `~/.continue`).

```bash
export PATH="$HOME/.local/bin:$PATH"; set -o pipefail
cn -p --auto --config $HOME/.mouseion-cn/config.yaml '<instruction>' </dev/null 2>&1 | stdbuf -oL tee /logs/agent/cn.txt
```

- `-p` (headless, prints the final answer), `--auto` (all 11 tools; without it `Write`/`Edit` are left out: "For the
  user" 1), `--config` (local file: no onboarding, no hub). The instruction goes in verbatim (`shlex.quote`); `cn`
  treats only the exact text `/compact` as a command in headless mode, so no framing is needed.
- Working directory: the task's (Harbor's default `cwd`, `/app` in Terminal-Bench); it lands in the system prompt.
- `SHELL` decides the Bash tool's shell (`$SHELL -l -c`, default `/bin/bash`).
- Exit status: 0 normally, 1 after `Exit` or a fatal API error; 0 also after `AskQuestion` (the run just stops).

## 4. Wrapper settings

- `HOME_DIRS = ("$HOME/.continue",)` (absolute path of the agent user's home in the container): sessions with the
  full history, `logs/cn.log`, `permissions.yaml`.
- `INSTALL_RECORD = "cn --version; node --version; cd $HOME/.mouseion-cn && npm ls --all"`.
- `RUN_MARK = "cn -p "`, `POST_EXIT_WAIT` empty: nothing is sent after the last reply (no title in headless mode, the
  `/cn/info` fetch happens at start-up).
- `populate_context_post_run`: token counts are in the session file's `usage` (optional; the proxy records usage
  anyway).
- The proxy never edits requests; nothing else differs from the product.
