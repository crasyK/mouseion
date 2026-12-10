# Drivers (offline, the real program)

- `harbor_cmd.py <agent> <out.json> '<kwargs json>'`: builds Harbor 0.27.0's adapter with `AgentFactory` and records
  every `exec` against a fake environment (Harbor 0.27.0 venv, `python -I`, under strace's connect block). Gave
  `harbor.md` §1–2 and the `config.toml` the scenarios carry.
- `vibe_run.sh <scenario.json> <work dir>`: runs the wheel's `vibe/_bin/vibe-rs` with Harbor's flags, `VIBE_HOME`,
  `HOME` and the app directory in the work dir, `env -i`, under `strace -f -e inject=connect:error=ENETUNREACH`;
  vibe-rs starts its app server through `VIBE_APP_SERVER_CMD` as `vibe_app_wrap.py`.
- `vibe_app_wrap.py`: blocks non-Unix sockets, swaps the `httpx`/`httpx2` transports for a recorder answering from
  the scenario (SSE when `stream` is set), then runs `vibe.app_server.stdio:main`. Writes `out/requests.jsonl` and
  `out/req<n>.bin` (exact bodies).
- Scenarios: `text.json`, `tools.json`, `git.json`, `compact.json`, `compact2.json` (README "Drivers").

Paths in the scripts point at the session scratchpad of 2026-11-26; set `S`/`V` to rerun elsewhere.
