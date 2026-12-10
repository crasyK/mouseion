# chess-legal-first (from Fausth 0.7.7)

> **Licence and attribution.** A native harness, not a rebuild: it was written for Fausth by Mouseion's author and
> is under Mouseion's own licence (MIT, `../../../LICENSE`). There is no upstream and no `UPSTREAM-LICENSE`. It came
> from Fausth up to 0.7.7, where it was the spec's §2 example (`examples/chess/`), its Python tools were
> `fausth.chess_tools`, and its browser host was `hosts/web/`; Fausth after 0.7.7 has a notes harness as §2's
> example and no chess (moved here by the maintainer's decision 44, 2026-12-10). Taken from Fausth's tag `v0.7.7`;
> the changes are listed below.

**What it is.** One model plays one chess move with three tools and two `pre_tool` hooks. `board_observe` reads the
position (FEN, side to move, check, `position_hash`), `board_legal_moves` lists every legal move in UCI and SAN, and
`board_move` plays a UCI move against a `position_hash` (stale hashes, illegal moves and non-UCI text come back as
failed calls the model sees). The hooks gate the move behind both reads: `observe-first` and `legal-moves-first` are
`core_called_since`, the second counted since the last `board_move`, so every move needs a fresh list of legal
moves. Limits: 12 steps, 12 tool calls.

**No recordings, no verify.** There is no original to record, so there is no `runs/` folder and no manifest;
`tools/verify.py` doesn't cover this entry. Its tests stand in for it:

- `tests/test_chess_tools.py`: the Python tools against `chess-tools.json` (111 vectors: the move rules, the
  extra tools, board renderings, the turn brief), the move-rule sentences, and the order the rules apply in.
  `CHESS_WRITE_VECTORS=1` rewrites the vectors from the cases (only on purpose: the browser twin must follow).
- `tests/test_runner.py`: the deployment names no endpoint and takes it from the environment, a deployment that
  leaves a tool unbound is rejected, `timeout_ms` ends a run with `host_end`, the harness runs on Fausth's
  command-line host with a scripted model (and the legal-moves-first hook denies an early move), and
  `run.py live` plays a move against a local endpoint.
- `web/chess-tools.test.ts`: the chess.js twin reproduces the same 111 vectors, and the tool results recorded in
  Fausth's `conformance/fixtures/chess/` (python-chess), byte for byte once canonical.
- `web/check.mjs`: the built page replays every Fausth conformance fixture in headless Chrome.

| File | What |
|---|---|
| `harness.yaml` | the harness (spec 0.7.7) |
| `deployment.kit.yaml` | the deployment as it ran on KIT's KI-Toolbox gateway (provider `kit`, GLM, low effort); endpoint, model and key from the environment |
| `chess_tools.py` | the tools on python-chess, as script bindings `(args, state)`; also `move_problem`, `render_board`, `turn_brief` for hosts that add a move-rule handler or a per-turn brief |
| `chess-tools.json` | the vectors both tool sets are tested against |
| `run.py` | the bare runner: `live` runs the harness on Fausth's Python host |
| `tests/` | the Python tests above |
| `web/` | the browser host: `page.ts` (TS engine + chess.js tools + a fixture replay), `chess-tools.ts` (the twin of `chess_tools.py`) and its test, `build.mjs` (one self-contained `dist/index.html`), `check.mjs`, `index.html`, `embedded.d.ts` |

## Run it

From Mouseion's root, after the setup in the README (plus `python-chess` in the venv, and `pnpm install` for
chess.js and esbuild):

```bash
.venv/bin/pip install 'chess>=1.10'          # or: uv pip install --python .venv/bin/python 'chess>=1.10'
export CHESS_BASE_URL=<OpenAI-compatible base URL> CHESS_API_KEY=<key>
export CHESS_MODEL=<model id> CHESS_PROVIDER=<provider name>   # defaults: kit.glm-5.3-flash, kit
.venv/bin/python harnesses/chess-legal-first/0.7.7/run.py live --user "Play the best move for White." \
  [--fen "<FEN>"] [--log run.log.jsonl] [--requests requests.jsonl]
```

In the browser: `pnpm chess:build` writes `harnesses/chess-legal-first/0.7.7/web/dist/index.html`, one
self-contained page. Open it, paste a key for an endpoint that accepts calls from a browser (OpenRouter does; KIT's
gateway allows only its own origin), and run. The key stays in the page's memory. The page also replays Fausth's
conformance fixtures with the TS engine (`#replay` runs them on load).

Tests:

```bash
.venv/bin/python -m unittest discover -s harnesses/chess-legal-first/0.7.7/tests
pnpm chess:test                                 # the chess.js twin against the same vectors
pnpm chess:build && CHROME=<chrome binary> pnpm chess:check   # the fixtures in headless Chrome
```

## Changes from Fausth v0.7.7

- **Bindings.** `fausth.chess_tools:<fn>` became `chess_tools:<fn>`, this folder's file (`from fausth.host import
  ToolError` instead of a relative import). Fausth 0.7.7's host imports a binding's module by name, so `run.py`
  puts this folder on `sys.path` (the loader). The `fausth/` submodule stays pinned at `v0.7.7`; Fausth after
  0.7.7 also finds `<module>.py` next to the deployment, so the same deployment works there without the loader.
- **Deployment.** The endpoint, model and provider are `${NAME}` / `${NAME:-default}`, filled in by `run.py` from
  the environment; the key variable is `CHESS_API_KEY`.
- **`spec: harness/0.7.7`** (the file at v0.7.7 still said `harness/0.7.2`, which the 0.7.7 schema rejects; the
  contents are unchanged).
- **Tests** on `unittest` (Mouseion's venv has no pytest); the chess tests of Fausth's `test_host.py` moved into
  `tests/test_runner.py`, with a test of `run.py live` against a local endpoint added.
- **Web host.** It imports the engine as `#fausth/*` (Mouseion's `package.json` subpath imports, the submodule's
  TS engine) and has no package of its own: chess.js and esbuild are Mouseion's dependencies, its scripts
  `chess:test`, `chess:build`, `chess:check`, and Mouseion's `tsconfig.json` type-checks it. `build.mjs` reads the
  fixtures from `fausth/conformance/fixtures/` and also embeds the host files of spec 0.7.2–0.7.7 (host values,
  detached results, host texts, token counts, history, session), which Fausth 0.7.7's build left out: with them all
  127 fixtures replay in the browser (112 without).
