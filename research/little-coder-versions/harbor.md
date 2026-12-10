# little-coder 1.20.0 on Harbor (Terminal-Bench)

## little-coder's adapter

`benchmarks/harbor_adapter/little_coder_agent.py` (`LittleCoderAgent`, a `BaseAgent`) with
`benchmarks/rpc_client.py` (`PiRpc`):

- starts `node_modules/.bin/pi --mode rpc --no-session --model <provider/model>` with `-e` for each of the 31
  extensions, `--tools ShellSession,ShellSessionCwd,ShellSessionReset`, `--no-context-files`,
  `--system-prompt AGENTS.md`, on the machine that runs Harbor;
- env: `LITTLE_CODER_BENCHMARK=terminal_bench`, `LITTLE_CODER_TB_MODE=1`, `LITTLE_CODER_MAX_TURNS=40`,
  `LITTLE_CODER_ALLOWED_TOOLS=<the three>`, `LITTLE_CODER_SESSION_ID=hb-<10 hex>`;
- sends one `prompt` (the TB framing, `prompt-assembly.md`), answers shell-session's extension-UI requests by
  `environment.exec` in the task container (`tool-results.md`), and ends at the first `agent_end`: stdin closed,
  3 s wait, pi killed. No thinking level is set (pi's default `medium`); no permission mode.

## Mouseion's wrapper (`runs/2026-12-10-little-coder-rec1/mouseion_little_coder.py`)

The adapter unchanged except:
1. pi runs in a controller container (`Dockerfile`: node 22.23.1-bookworm-slim, the npm tarball sha-checked,
   `npm ci --ignore-scripts`, `/work` as cwd, user `node`), so the files the write guard and project-context see are
   fixed (`/opt/fs-list.txt`, kept as `controller-fs.txt.gz`) plus `docker diff` after the run.
2. The endpoint: `LLAMACPP_BASE_URL=http://192.0.2.1:8789/r/<trial>/v1`, the proxy key as
   `LLAMACPP_API_KEY`, `models.json` declaring `z-ai/glm-5.3-flash` under the `llamacpp` provider (window 32768,
   max tokens 4096, reasoning).
3. `LITTLE_CODER_PERMISSION_MODE=accept-all`: the adapter sets none, and 1.20.0's permission gate in `auto`
   refuses most shell commands in ShellSession; little-coder's README and its other benchmark runners use accept-all.
4. After the adapter returns, the container is killed (killing the `docker run` client doesn't stop it).
5. The world log (`agent/world.jsonl`: session id, pi's argv and env without keys, each raw exec) and
   `agent/fs-diff.txt`.

Task containers are Harbor's normal ones (their usual network); the proxy key is only in the controller container.
Tasks: the coding rounds' smoke `fix-git` and the 10 tasks of `runs/2026-11-25-pi-rec1/`, `-n 2`,
`--agent-timeout-multiplier 3`.
