# Drivers (offline captures of Cline CLI 3.0.75)

Paths in the scripts point at the 2026-11-26 session scratchpad (`S=/tmp/claude-1000/-home-mark-research/2afae0b1-…/scratchpad`).
Build the jail with `gcc -O2 -o netjail netjail.c`.

npm tarballs (sha256), downloaded with `npm pack` into `$S/dl/cline-npm/`:

| Package | sha256 |
|---|---|
| `cline@3.0.75` | `af993327bd5ffa017293fc0efcd19372710c722009e252fdcb63e13658a3f336` |
| `@cline/cli-linux-x64@3.0.75` | `e2fee40340a2bb248830f8e2a361e4b93b148a9ed90d246e69af3627176ea96d` |
| `@cline/core@0.2.1` | `bf8e48916cc1416b10582097fe9c0a6f7147abf67ecb29007e40f19517307195` |
| `@cline/llms@0.2.1` | `df9fdaaf2baa83d14615bd84c0d8a27857c33e8be1b898b47a8902be8d5e3971` |
| `@cline/agents@0.2.1` | `1b33cba40026ad4d904d644ba74505480b3849ae25349c7eebb16c6d1167fb1b` |
| `@cline/shared@0.2.1` | `6fb6b2f035f95cd8e73c6abd6b5aa36d7e0816d60d909efe36136b2e7c9444fc` |
| `@cline/sdk@0.2.1` | `ddec7bc8a7b5c022bdd18a772c054e4854db8ad62c85d014295d0a84e570fd92` |

- `netjail.c`, `stub.py`, `capture.py`: as in `research/grok-build-versions/drivers/` (seccomp jail, recording stub that
  never answers a model request, capture that kills the process after the first model request).
- `harbor_cmd.py`: Harbor 0.27.0's adapter against a stand-in environment:
  `OPENAI_API_KEY=sk-DUMMY harbor_cmd.py OUT cline-cli 3.0.75 '{"reasoning_effort":"high","cline_version":"3.0.75"}' '{"base_url":null,"model_api_format":null}'`
  (with a base URL the adapter refuses to start).
- `ccap.sh <label> <port> auth|run`: the shipped binary (`@cline/cli-linux-x64/bin/cline`) under the jail; `auth`
  writes `providers.json` with the stub's base URL, `run` uses Harbor's env, `globalState.json` and argv with
  `-P openai-compatible`. Env knobs: `PROV`, `THINK`, `PRE_CMD`, `TASK`, `RESUME` (`--id`: forces the TUI, so unusable
  headless), `MINM`/`AFTER`/`MAXW`.
- `cline-wire.mjs <port> <c1 requests.jsonl> first|history`: Cline's own `@cline/llms` 0.2.1 gateway (installed with
  `npm install --ignore-scripts @cline/llms@0.2.1 @cline/shared@0.2.1 ai@7.0.136 @ai-sdk/openai-compatible@3.0.67
  @ai-sdk/provider-utils@5.0.58` into `$S/dl/cline-llms-env`, versions as in the tag's `bun.lock`), run with Bun 1.4.0
  under the jail. `first` rebuilds the binary's first request (byte-identical); `history` adds a synthetic history.
- `cline-write-artifacts.py`: writes the folder's `.txt`/`.json` files from the captures.

Runs used: `c1` (first request), `c2` (git repo with `AGENTS.md`), `cw1` (gateway, first request), `cw2` (gateway,
history request).

```bash
./ccap.sh c1 47841 auth && ./ccap.sh c1 47841 run
python3 -I capture.py --label cw2 --workdir $S/runs --port 47845 --after 3 --max-wait 30 --cwd $PWD \
  --env HOME=$S/runs/c1/home --env PATH=/usr/bin:/bin -- ~/.bun/bin/bun $PWD/cline-wire.mjs 47845 $S/runs/c1/requests.jsonl history
```
