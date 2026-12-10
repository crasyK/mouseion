# Drivers (offline)

- `harbor_cmd.py <agent> <out.json> '<kwargs json>'`: builds Harbor 0.27.0's adapter with `AgentFactory` and records
  every `exec` against a fake environment (run with a Harbor 0.27.0 venv, `python -I`, under strace's connect block).
- `swe_scenarios.py <out dir> <runtime-effective.yaml>`: writes the scenarios (`harbor-default`, `main`, `submit`,
  `retry`); `b400`, `ctx`, `shapes` were variants of `retry`/`main` (README).
- `swe_side.py <scratch> <scenario.json> <out dir>`: SWE-agent's own config parsing, agent, tools, LiteLLM and OpenAI
  SDK, with recording httpx/httpx2 transports and a fake `SWEEnv`; writes `requests.json`, `req<n>.bin`,
  `recording.jsonl` (the proxy's format), `meta.json`. Run with the SWE-agent venv's Python, `-I`, under
  `strace -f -qq -e trace=connect -e inject=connect:error=ENETUNREACH`.

`runtime-effective.yaml` is `config/default.yaml` after Harbor's patch script (`harbor.md` §2), made by running that
script on a copy.
