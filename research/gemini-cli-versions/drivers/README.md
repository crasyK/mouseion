# Drivers (offline captures of Gemini CLI 0.71.1)

Paths in the scripts point at the 2026-11-26 session scratchpad (`S=/tmp/claude-1000/-home-mark-research/2afae0b1-…/scratchpad`);
the npm tarball unpacked at `$S/dl/gemini-npm/x/package`. Build the jail with `gcc -O2 -o netjail netjail.c`.

- `netjail.c`, `stub.py`, `capture.py`: as in `research/grok-build-versions/drivers/` (seccomp jail: only loopback,
  DNS refused and logged; recording stub that never answers a model request; capture kills the process after the
  first model request(s)). Here the stub and capture also treat `generateContent`, `GenerateContent`, `countTokens`
  paths as model requests, and `stub.py --reply-if SUBSTR=FILE` answers a matching **non-streaming** request with a
  canned JSON body (used only for the two compression side requests).
- `harbor_cmd.py`: Harbor 0.27.0's adapter against a stand-in environment (prints every command, runs nothing):
  `harbor_cmd.py OUT gemini-cli 0.71.1 '{"reasoning_effort":"high"}' '{"model_name":"gemini/kit.glm-5.3-flash","model_api_format":"google_generate_content"}'`.
- `harbor-settings.json` (byte-exact copy of what Harbor writes, no trailing newline), `settings-noeffort.json`.
- `gcap.sh <label> <port> [extra args]`: the bundle with Harbor's settings, env and argv under the jail. Env knobs:
  `SETTINGS`, `MODEL`, `PRE_CMD` (prepare the cwd, e.g. a git repo), `MINM`/`AFTER`/`MAXW` (capture timing),
  `REPLY_IF`, `NODE_PRE` (e.g. `--import gcap-hook.mjs`), `BUNDLE` (the patched copy), `EXTRA_ENV`.
- `patch-gemini.py SRC DST`: copies the bundle and adds one hook line at the start of `GeminiClient.processTurn` and a
  switch on the compression check's `force` argument (all four core chunks).
- `gcap-hook.mjs` (loaded with `node --import`): on the first `processTurn`, appends `inject/<x>.json`'s `turns` to the
  chat's initial history, replaces the request with its `message` parts, and optionally sets `forceCompress` or calls
  the loop check.
- `inject/r2.json` (request 2), `compress.json` (forced compression), `loop.json` (loop check),
  `canned-summary.json` (the stub's reply to the compression requests).
- `gemini-write-artifacts.py`: writes the folder's `.txt`/`.json` files from the captures.

Runs used: `g1` (first request), `ggit` (git repo with files), `gnoeff` (no effort alias), `g2` (request 2), `gcomp`
(compression), `gloop` (loop check).

```bash
./gcap.sh g1 47831
NODE_PRE="--import $PWD/gcap-hook.mjs" BUNDLE=$S/gemini-patched/bundle EXTRA_ENV="--env GCAP_INJECT=$PWD/inject/r2.json" ./gcap.sh g2 47832
MINM=3 REPLY_IF="state_snapshot=$PWD/inject/canned-summary.json" NODE_PRE=… BUNDLE=… EXTRA_ENV="--env GCAP_INJECT=$PWD/inject/compress.json" ./gcap.sh gcomp 47833
```
