# Drivers (offline, the real program; Code Puppy 0.0.971)

Paths point at the 2026-11-26 session scratchpad (`S=/tmp/claude-1000/-home-mark-research/ce06ae5f-…/scratchpad`);
Code Puppy was installed there with Harbor's command and `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `UV_TOOL_DIR`,
`UV_TOOL_BIN_DIR` in the scratchpad. Nothing here contacts a model; every tool call is scripted by me.

- `netjail2.c` (`gcc -O2 -o netjail2 netjail2.c`): `netjail2 LOG PORTS cmd…`. Seccomp user notification on
  `connect`/`sendto`/`sendmsg`/`sendmmsg`, `io_uring` disabled. Loopback only to `PORTS`; port 53 refused at
  `connect()` (so DNS can't leave via `write()`/`writev()`/`send()` on a connected socket), DNS in
  `sendto`/`sendmsg`/`sendmmsg` parsed, logged, refused (every `sendmmsg` entry checked); systemd-resolved, nscd and
  D-Bus Unix sockets refused. Changes against round 3's `netjail.c` are in its header.
- `jailtest.py <port>`, `jailtest.js`: the jail's self-test (all outside paths refused, the listed port allowed).
- `scripted_stub.py`: round 6's scripted Chat Completions stub (SSE, `reasoning_content`, split tool-call deltas,
  HTTP errors).
- `cp_run.sh <label> <scenario.json> <port> [task]`: Harbor's exact flags and config (`extra_models.json` pointed at
  the stub, `puppy.cfg` as Harbor writes it, plus `extra-cfg-<label>` if present; `CP_CTX=<n>` adds
  `context_length`), `HOME` and `app/` (copied from `app-<label>/` if present) under `$S/runs/<label>`, `env -i`,
  in the jail. `CP_EXTRA_ENV` adds variables (used once for `sitelog`).
- `sitelog/sitecustomize.py`: logs every `getaddrinfo` host (one run, via `PYTHONPATH`).
- `cp_inspect.py`: loads the plugins and lists every registered callback by phase.
- `harbor_cmd.py`, `harbor_cmd_nofmt.py`: Harbor 0.27.0's adapter against a fake environment (with and without
  `--api-format`).
- Scenarios: `text`, `tools` (also `toolshigh` with `extra-cfg-effort`), `shapes`, `subagent`, `agentsmd` (app dir:
  `git init` + `AGENTS.md`), `multiline` (`text.json` with a multi-line task), `empty`, `errors`, `compact2`
  (`CP_CTX=12000`, `extra-cfg-compact2`); `compact` was `compact2` with `CP_CTX=40000` and a 30 KB file.

Jail self-test output (2026-11-26): every UDP connect+write/writev, sendto, sendmsg to 127.0.0.53, 127.0.0.1 and
8.8.8.8 port 53 failed with ENETUNREACH (names logged for the sends); unconnected write EDESTADDRREQ; getaddrinfo
EAI_AGAIN; TCP to 1.1.1.1:443, v4-mapped, 127.0.0.1:631 refused; the resolved socket refused; the listed port
connected. Node: `dns.lookup` EAI_AGAIN, c-ares ECONNREFUSED, `fetch` EAI_AGAIN, TCP ENETUNREACH.
