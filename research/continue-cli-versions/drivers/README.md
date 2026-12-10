# Drivers (offline, the real program; Continue CLI 1.5.47)

Paths point at the 2026-11-26 session scratchpad (`S=/tmp/claude-1000/-home-mark-research/ce06ae5f-…/scratchpad`).
`cn` was installed there with `npm_config_cache=$S/npmcache npm install --ignore-scripts --prefix $S/cn-install
@continuedev/cli@1.5.47` (the tarball's integrity matches the registry). Nothing here contacts a model or Continue's
hub; every tool call is scripted by me.

- `netjail2.c`, `jailtest.py`, `jailtest.js`: the jail and its self-test (same files as `code-puppy-versions/drivers`).
- `scripted_stub.py`: the scripted Chat Completions stub (round 6).
- `cn_run.sh <label> <scenario.json> <port> [task]`: `cn -p --auto --config <cfg> "<task>"` (`CN_AUTO=" "` drops
  `--auto`), `HOME` and `app/` (copied from `cnapp-<label>/` if present) under `$S/runs/cn-<label>`, `env -i`, in the
  jail. Config: `cncfg-<label>.yaml` if present (`__PORT__` replaced), else a minimal one with a literal dummy key.
  `CN_EXTRA_ENV` adds variables (`MOUSEION_PROXY_KEY` for `cncfg-wrapper.yaml`; `NODE_OPTIONS=--require=dnslog.cjs
  CN_HOSTLOG=<file>` for host logging).
- `dnslog.cjs`: logs every DNS lookup, `http(s).request` and `fetch` URL with its call site.
- Scenarios: `text.json` (also `noauto`, `multiline`, `agentsmd`), `cntools.json` (also `wrapper` with
  `cncfg-wrapper.yaml`), `cnshapes.json`, `cnerrors.json`, `cnempty.json`, `cnask.json`, `cnexit.json`,
  `cncompact.json` (with `cncfg-compact.yaml`).
