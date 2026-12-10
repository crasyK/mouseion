# Contributing a harness

An entry is accepted when its recordings replay as expected in `tools/verify.py` and its original's licence allows
publishing a derivative. The existing entries are the best templates: `harnesses/pi/1.5.2/` (TypeScript),
`harnesses/hermes/0.22.6/` (Python), `harnesses/codex/0.162.1/` (Rust), and for a non-coding harness
`harnesses/storm/1.1.1/` or `harnesses/browser-use/1.0.12/`.

## 0. Check the licence first

Read the original's licence before copying anything. Open-source licences that allow derivative works (MIT, BSD,
Apache-2.0, the Unlicense, …) fit this repository. A harness whose original is closed, source-available with use
restrictions, or under a licence that would bind the whole repository (AGPL, for example) belongs in a **private
collection** (`private/`, below), not here. When in doubt, keep it private and ask in an issue.

## 1. Research: `research/<entry>-versions/`

From the original's source (or its shipped package), offline. Never run the original's agent loop against a real
endpoint while researching; when you execute its own prompt or request builders, block the network and use a mock
transport. The usual files:

| File | What |
|---|---|
| `README.md` | sources, version, commit or package hash, licence, how the harness is installed and started |
| `prompt-assembly.md`, `system-prompt-<v>.txt` | how the system prompt is built; every value the host fills in |
| `tools-<v>.json` | the tool definitions exactly as sent, in the order sent |
| `request-assembly.md`, `example-request-<v>.json` | the request body: key order, parameters, reasoning, streaming, how history and tool results go back |
| `tool-results.md` | how each tool's results and errors are worded; caps and truncation |
| `side-calls.md` | every other request (titles, summaries, probes, retries): when and why |
| `compaction.md`, `memory.md` | when and how it compacts; memory between turns or runs (or that it has none) |

## 2. The entry: `harnesses/<entry>/<version>/`

| File | What |
|---|---|
| `harness.yaml` (+ included files) | the Fausth harness file: prompts, tools, hooks, texts, as the original sends them |
| `run.ts` / `run.py` / `src/*.rs` + `Cargo.toml` | the bare runner in the original's language: `replay <recording> [--report] [--log]` and `live …` |
| `wire.*`, `tools.*` | what the engine can't hold: the original's request bytes, its tools' result wording |
| `NOTES.md` | source and version, the licence and attribution block (below), how the original maps to Fausth, a numbered gap table |
| `SPEC-DIFF.md` | what Fausth would need to express the gaps, as concrete proposals |
| `checks/` | the static check: the original's own builders run offline and compared with the rebuild byte for byte, plus a synthetic recording that `replay` passes and a one-byte change it catches |
| `UPSTREAM-LICENSE`, `UPSTREAM-NOTICE` | the original's licence text and, when it has one, its NOTICE file, copied verbatim |

**Licence and attribution.** Copy the original's licence (and NOTICE) into the entry folder, and open `NOTES.md` with
a block that names the original, its version, licence and copyright lines, the files you copied, and what you
changed (its texts carried into a Fausth file, its logic ported into a replay runner). Add the entry to
`LICENSES.md`. If the upstream itself carries texts of another product, say so in a provenance note, as the qwen-code
or opencode entries do.

**The runner library.** Use `lib/` for everything that isn't the harness's own (reading recordings, comparing
requests, verdicts, replay streams, the command line): `lib/README.md` lists the modules. Find it without fixed
depths, so the entry also works inside `private/`:

- Python: `sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" /
  "mouseion_lib").is_dir()) / "lib" / "py"))`; Fausth comes from the venv.
- TypeScript: `import … from "#lib/<module>.js"` and `"#fausth/<module>.js"` (subpath imports in `package.json`).
- Rust: `mouseion-lib = { path = "../../../lib/rs" }`, `fausth = { path = "../../../fausth/engines/rs" }`.

Paths into the entry's own `research/` and `runs/` stay relative to its collection.

## 3. Record: `runs/<date>-<entry>-rec1/`

Run the original as shipped, at a pinned version, on real tasks, with the recording proxy between it and the model
(`proxy/README.md`): base URL `http://<proxy host>:8788/r/<recording id>/v1`, one recording id per task. For
Terminal-Bench through Harbor, a wrapper subclassing the original's Harbor adapter and `harbor_ext/mouseion_base.py`
gives each trial its own recording id; see `runs/2026-11-25-hermes-rec1/` (`mouseion_hermes.py`,
`record-hermes.sh`). The run folder keeps the wrapper, the driver script, the task list and a `README.md` with the
setup and what happened. **Recordings never go into git**: they hold the original's full traffic. Keep them in your
`recordings/` folder (or `$MOUSEION_RECORDINGS`).

## 4. Manifest and verify

`runs/<run>/manifest.json` names the runner and each recording's expected verdict:

```json
{"entry": "pi/1.5.2", "runner": ["node", "--import", "tsx", "harnesses/pi/1.5.2/run.ts", "replay"],
 "recordings": [{"recording": "<id>", "args": [], "expect": "TOKEN-IDENTICAL", "expect_wire": "WIRE-IDENTICAL"}]}
```

Verdicts are `TOKEN-IDENTICAL`, `TOKEN-IDENTICAL AS FAR AS RECORDED` (a run that ended early) and, when the wire is
compared, `WIRE-IDENTICAL[ AS FAR AS RECORDED]`. Paths are relative to the collection's root; an argument starting
with `recordings/` is read from the recordings folder. Then:

```bash
python3 tools/verify.py --run <entry>      # your runs
python3 tools/verify.py                    # everything, before you open a pull request
```

A pull request adds the entry folder, its research folder, its run folders (without recordings), the `LICENSES.md`
row and, if Fausth's spec could close a gap, the `SPEC-DIFF.md` proposals. Since reviewers can't replay your
recordings, describe how you recorded them and paste verify's table for your runs.

## Private collections

Keep entries that can't be published in a separate git repository checked out at `private/` (git-ignored here),
with the same layout: `private/harnesses/`, `private/runs/`, `private/research/`, `private/docs/`. Its runners use the
same library (found by the searches above; a Rust entry there adds one `../` to its Cargo paths), and
`tools/verify.py` runs its manifests from `private/`, using this repo's `.venv` and recordings folder. An entry moves
between the two by moving its folders (and, for Rust, its Cargo paths).
