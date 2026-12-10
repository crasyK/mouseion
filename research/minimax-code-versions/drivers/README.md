# Drivers (offline captures, round 7 part 2: ZCode 4.0.0, MiniMax Code 0.7.10; the same files in both folders)

Paths in the scripts point at the 2026-11-26 session scratchpad
(`SP=/tmp/claude-1000/-home-mark-research/1a21e797-18eb-4599-bf5a-c5fd8c0e720d/scratchpad`; ZCode checkout build at
`$SP/zbuild`, MiniMax installed at `$SP/mm-inst`, runs in `$SP/runs/<label>/`). Build the jail with
`gcc -O2 -o netjail netjail.c`. Nothing here contacts a vendor; no model-chosen command runs (one scripted `echo hi`,
chosen by me, ran inside the jail in a scratch cwd).

- `netjail.c`: round 6 part 2's jail, unchanged: seccomp user notification on `connect`/`sendto`/`sendmsg`/
  `sendmmsg`/`write`/`writev`; only loopback and Unix sockets; DNS queries parsed, logged and refused, **including
  those written with `write`/`writev` on a connected UDP socket** (Go's resolver; Node used `sendto`/`sendmsg` here);
  `io_uring` off.
- `mstub.py`: round 6 part 2's recording stub, plus one change: a POST to `…/input_tokens` is recorded and answered
  `404 {"detail":"Not Found"}` (MiniMax's token-count probe; what KIT answers is not known).
- `capture.py`: unchanged except that `…/input_tokens` paths don't count as model requests.
- `harbor_cmd.py`: Harbor 0.27.0's adapter against a stand-in environment (records each exec, runs nothing); used for
  `mcode` with a Harbor 0.27.0 venv from an earlier session.
- `z_prep.sh LABEL PORT [level|-]`: scratch `HOME` with a personal provider file (`kit`, `kit.glm-5.3-flash`,
  `reasoningLevel`); `z_run.sh LABEL PORT AFTER MINMODEL MAXWAIT "stub args" -- <zcode args>` (env `ZC`, `EXTRA_ENV`).
- `mm_prep.sh LABEL PORT`: Harbor's configure step for `mcode` (provider remove/add under the jail, `sed`, `cp`, the
  `printf %s '\nagents:…'` append); `mm_run.sh` the same as `z_run.sh` for `mcode` (`MINIMAX_DATA_DIR`,
  `OPENAI_API_KEY=sk-DUMMY-KEY`). Node: system Node 22.23.1 for MiniMax (Harbor installs Node 22 with nvm), the
  downloaded Node 24.14.0 for ZCode.
- `logfetch.mjs`: a Node `--import` preload that logs every outside DNS lookup, `http(s).request` and socket connect
  with a stack, and can redirect named hosts (`REDIRECT_HOSTS`, `REDIRECT_PORT`) to a local port.
- `tlsrec.py`: a local TLS recorder (self-signed certificate; `NODE_TLS_REJECT_UNAUTHORIZED=0` in the jailed process)
  that answers 404 and records method, path, headers and body; with `logfetch.mjs` it showed MiniMax's three GETs to
  `agent.minimax.cn` (run `m3`).
- `extract_r7.py zcode|mcode OUTDIR`: writes the `system-prompt-*`, `first-messages-*`, `tools-*`, `compaction-*`,
  `subagent-*` and `example-request-*` files from the captures, host values as `${…}`.

Typical runs:

```bash
bash z_prep.sh z2 48212                                        # personal provider, reasoningLevel high
bash z_run.sh z2 48212 10 3 120 "--script $SP/runs/z2/script.json" -- \
  --prompt 'Read hello.txt and tell me what it says.' --cwd $SP/runs/z2/app --mode yolo --output-format stream-json
bash mm_prep.sh m2 48312                                       # then add thinking.defaultEffort to harbor-config.yaml
bash mm_run.sh m2 48312 10 3 120 "--script $SP/runs/m2/script.json" -- exec \
  --model custom_provider:harbor-openai/kit.glm-5.3-flash --config $SP/runs/m2/data/harbor-config.yaml \
  --permission full --output-format stream-json 'Read hello.txt and tell me what it says.'
```

Cleanup: the ZCode build (and possibly its runs) left a Node 24.14.0 compile cache in `/tmp/node-compile-cache/v24.14.0-…` and tsx cache files
in `/tmp/tsx-1000/`, and two small files appeared in Node 22.23.1's cache `/tmp/node-compile-cache/v22.23.1-…` during the MiniMax runs (probably the `logfetch.mjs` preload); all removed. `npm view`/`npm pack` wrote debug logs to `~/.npm/_logs` (removed) and cache entries
to `~/.npm/_cacache` (left: shared npm cache). Neither harness wrote outside its scratch `HOME`/data directory.
