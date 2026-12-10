# Drivers (offline captures, round 8: Trae Agent e839e55)

Paths point at the 2026-11-26 session scratchpad (`SP=/tmp/claude-1000/-home-mark-research/af95d551-0361-4c64-a1f6-1a8e98845cb0/scratchpad`):
installs in `$SP/trae-tool/` (`env-lock/`, `env-feb/`, and `tools/` + `bin/` for today's resolution), runs in
`$SP/runs/<label>/`. Build the jail with `gcc -O2 -o netjail netjail.c` (`capture.py` runs `./netjail` from this
folder). Nothing here contacts a vendor or runs a model-chosen command (scenario `basic`/`args` run two fixed `echo`
commands of ours).

- `netjail.c`, `mstub.py`, `capture.py`: as in `research/crush-versions/drivers/` (round 6's jail with `write`/`writev`
  trapping, plus systemd-resolved and D-Bus sockets refused; the scripted stub; the capture driver).
- Installs (`UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR` in `$SP/trae-tool`,
  `UV_CONCURRENT_DOWNLOADS=4`):
  `uv tool install --python 3.12 [-c constraints-…txt] "trae-agent[test,evaluation] @ git+https://github.com/bytedance/trae-agent.git@e839e559ac61bdd0e057c375dd1dee391fee797d"`.
  `constraints-uvlock.txt` = `uv export --frozen --no-hashes --extra test --extra evaluation --no-emit-project` of the
  repo's `uv.lock` (markers stripped); `constraints-2026-02-05.txt` = `uv pip compile --python 3.12 --exclude-newer
  2026-02-05T12:00:00Z`; `freeze-*.txt` = what got installed (`freeze-today-2026-11-26.txt` is the failing one).
- `harbor_cmd.py OUTDIR trae-agent <version> '{}' '<AgentConfig overrides>'`: Harbor 0.27.0's adapter against a
  stand-in environment (a Harbor 0.27.0 venv; prints the commands; `socket.connect` blocked).
- `trae_prep.py RUN PROVIDER PORT SCENARIO`: scratch `home/`, `app/notes.txt`, `logs/trae_config.yaml` exactly as
  Harbor writes it (base URL → the stub), the stub script. Scenarios `basic`, `args`, `hold`.
- `trae_run.sh LABEL PROVIDER PORT SCENARIO [TASK]`: prep + Harbor's `trae-cli run …` line under the jail
  (`TRAE_ENV=lock|feb|today`).
- `sdk_order.py PORT`: one Responses and one Chat Completions request with Trae's keyword arguments through whichever
  openai SDK runs it (key order, headers).
- `extract_trae.py RUNS OUTDIR`: writes the `system-prompt-*`, `first-messages-*`, `tools-*`, `example-request-*` files.
- `pyjson_check.py`: re-serialises recorded bodies (22 of 22 identical for t1–t4 and sdk-*).

```bash
TRAE_ENV=lock MINM=3 AFTER=4 bash trae_run.sh t1 openai 47921 basic       # Responses route
TRAE_ENV=lock MINM=3 AFTER=4 bash trae_run.sh t2 openrouter 47923 basic   # Chat Completions route
TRAE_ENV=lock MINM=2 AFTER=6 bash trae_run.sh t3 openrouter 47925 args    # argument text, name case, bad JSON
```
