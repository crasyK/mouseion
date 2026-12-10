# Harbor 0.27.0 and fx 0.0.16

Source: `harbor/agents/installed/fx.py` (1,089 lines) and `fx_dev.py` (Apache-2.0), captured with
`drivers/harbor_cmd.py` (adapter run against a stand-in environment; nothing executed). The board's `HFFx` from its
trial config and the session's provider binding. Nothing was run under Harbor.

## 1. Install

As root: make sure `curl bash ca-certificates tar coreutils tmux` exist. As the agent:

```bash
set -euo pipefail; curl -fsSL https://fx.sh/setup.sh | bash -s -- v0.0.16 && export PATH="$HOME/.local/bin:$PATH" && fx --version
```

`setup.sh` (fetched at install time, not pinned) downloads `https://releases.fx.sh/v0.0.16/fx-linux-x86_64.tar.gz`
(same bytes as the GitHub release asset, sha256 `f0fb822c…0599`) without a checksum check and installs
`~/.local/bin/fx`. `fx-dev` instead upgrades to the dev channel and checks `fx status --json`.

## 2. Settings and model connection

`-m openai/kit.glm-5.3-flash --base-url <url> --model-api-key-name <ENV>` (any provider other than the Vercel gateway)
writes `~/.fx/settings.json` (`json.dumps`, uploaded, `mv`, `chmod 600`):

```json
{"effort": "high", "providers": {"runtime": {"protocol": "openai-chat-completions", "base_url": "<url>", "auth": {"type": "bearer", "env": "AI_GATEWAY_API_KEY"}}}}
```

`effort` only with `--ak reasoning_effort=…` (it has no effect on the wire, README). Env for the run:
`AI_GATEWAY_API_KEY=<key>`, `FX_AUTO_UPGRADE=0`, `FX_MODEL=kit.glm-5.3-flash`, `FX_PROVIDER=runtime`, `FX_SOUND=0`
(+ `VERCEL_OIDC_TOKEN` on the gateway route). MCP servers go to `~/.fx/mcp.json`, skills to `~/.fx/skills/`.

## 3. Run

```bash
ls -1 "$HOME/.fx/sessions/v2" > /tmp/harbor-fx-sessions-<hex> 2>/dev/null; export PATH="$HOME/.local/bin:$PATH"; \
fx ask --yolo --json -- '<instruction>' < /dev/null | stdbuf -oL tee /logs/agent/fx.json
```

Then the new session folders are copied to `/logs/agent/sessions/v2/`; the ATIF is converted from `log.jsonl`
(`convert_fx_session`). `--max-agent-steps` maps to `FX_MAX_AGENT_STEPS`. Capabilities: `base_url`,
`reasoning_effort`, `atif`, `skills`, `mcp_servers`. fx exits after its last reply (nothing after it).

## 4. What the board changed (`HFFx`)

Provider `hlb` = `{"protocol": "openai-chat-completions", "base_url": "http://127.0.0.1:8787/reasoning-content/v1",
"auth": {"type": "bearer", "env": "HLB_FX_API_KEY"}}` (recovered from the session's binding hash), model
`zai-org/GLM-5.3-Flash:zai-org`, `reasoning_effort` (no effect on the wire; its meter raised every request to the run's
effort), `context_window` 1,048,576 (so compaction ran there). The sandbox-local URL is why the board never hit fx's
http rule.

## 5. What Mouseion's wrapper must change, and why

| Change | Why |
|---|---|
| **A local forwarder** in the container: `127.0.0.1:8788` → `192.0.2.1:8788` (a small Python or `socat` relay started before `fx ask`, stopped after), and base URL `http://127.0.0.1:8788/r/__TRIAL__/v1` | fx refuses `http://192.0.2.1:8788/…` (`InsecureBaseUrl`): plain http only to loopback. The body is unchanged by the hop; only the `host` header names `127.0.0.1:8788` |
| The forwarder must pass requests byte for byte (no re-encoding, keep `connection: close` semantics) and log nothing itself | the recorder is the source of truth |
| Effort: nothing works on fx's side (no key in its writer). Conservative: leave it (KIT's default). Alternative for the user: the recorder adds `reasoning_effort` after recording | README "For the user" |
| Leave the window unset (as shipped: no auto-compaction, no `max_tokens`) | the user's choice; setting `model_metadata` changes the requests |
| `HOME_DIRS`: `~/.fx/sessions` (Harbor copies the run's), `~/.fx/settings.json` | the session log is the harness's own record of every message |
| `INSTALL_RECORD`: `fx --version`, `fx status --json` (`build_revision`), `sha256sum ~/.local/bin/fx`, the `setup.sh` sha256 | installer and tarball are unpinned |
| `RUN_MARK`: the session id from `fx.json` (`session_id`) | fx sends no per-run id on the wire |
| `POST_EXIT_WAIT`: none | no request after the last reply |
| Keep `~/.fx` at 0755 or 0700 (root's umask 022 does) | a group-writable `~/.fx` makes fx ignore the settings (`UnknownConfiguredProvider`) |
