# Mouseion

A library of dissected agent harnesses. Each entry is a rebuild of a real harness (pi, Hermes Agent, Codex,
SWE-agent, …) as a [Fausth](https://github.com/crasyK/fausth) harness file, with a bare runner in the original's
language, notes on what the original does, and recordings that prove the rebuild faithful: replayed against the
original's own traffic, the rebuild sends the same requests, token for token.

Named after the research institute in Alexandria that housed the Great Library. Its scholars did the first
systematic dissections, and its library copied every book found on ships in the harbour, kept the original and
handed back the copy.

## How an entry is proven

1. **Record.** The original harness runs on real tasks (Terminal-Bench 2.1 for coding agents; browser, research,
   data and other task sets for the specialized ones) with the recording proxy (`proxy/`) between it and the model.
   The proxy keeps every request and every reply byte for byte.
2. **Replay.** The entry's runner runs the Fausth harness file on Fausth's engine and is fed the recorded replies
   and the recorded tool results in order.
3. **Compare.** Each request the rebuild sends is compared with the original's: as JSON (token-identical), as bytes,
   and where checked as the whole sequence on the wire. A recording that ends early (a cut-off run) is compared as
   far as it was recorded.

Every recording has an expected verdict in its run's `runs/<run>/manifest.json`; `tools/verify.py` replays them all
and fails on any change. What Fausth couldn't express when an entry was built is in its `SPEC-DIFF.md`; those gaps
drove Fausth's 0.7.x releases.

## Layout

| Path | What |
|---|---|
| `harnesses/<entry>/<version>/` | the harness file(s), the bare runner, `NOTES.md` (source, licence, what the original does), `SPEC-DIFF.md`, `checks/` (static checks against the original), the original's licence |
| `runs/<date>-<entry>-<run>/` | a recording run: how it was recorded (wrappers, task lists), `manifest.json` with each recording's expected verdict |
| `research/<entry>-versions/` | the research behind an entry: how the original assembles requests, its tools, compaction, side calls |
| `lib/` | the shared runner library (Python, TypeScript, Rust twins): recordings, comparison, verdicts, replay |
| `proxy/` | the recording proxy (stdlib Python), with API translation for Responses and Gemini clients |
| `tools/verify.py` | replays every recording of every entry |
| `tools/atlas/` | figures across entries (sizes, request shapes, overlap, the cross-harness study) |
| `site/`, `tools/site/` | the site: every entry drawn, click a part for its data (`tools/site/SKILL.md`) |
| `harbor_ext/` | the shared mixin of the Harbor wrappers that record a harness (one recording id per trial, saved home folders) |
| `fausth/` | Fausth, pinned as a git submodule at `v0.7.8` |
| `recordings/`, `data/` | local only, never committed (see below) |
| `private/` | optional, git-ignored: a private collection with the same layout (see below) |

## Setup and verify

```bash
git clone --recurse-submodules <this repo> mouseion && cd mouseion
pnpm install                                   # tsx, TypeScript, jsonrepair
(cd fausth && pnpm install)                    # the Fausth TypeScript engine's own dependencies
python3 -m venv .venv
.venv/bin/pip install pyyaml jsonschema jinja2
.venv/bin/pip install -e fausth/engines/py --config-settings editable_mode=compat
mkdir -p lib/data && curl -fsSL -o lib/data/o200k_base.tiktoken \
  https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken   # sha256 in lib/README.md
python3 tools/verify.py                        # Node 22 on PATH; cargo for the Rust entries
```

(`editable_mode=compat` installs Fausth by path, so the submodule folder `fausth/` at the root doesn't shadow the
package under `python -m`.) Recordings are not in this repository: they hold the originals' full traffic. Put them
in `recordings/` (or point `MOUSEION_RECORDINGS` at a folder); `tools/verify.py` reports a missing one as
`recording missing`. Some entries' replays also read world logs from the same folder. Record your own with the
proxy (`proxy/README.md`) and the run folders' wrappers.

```
python3 tools/verify.py                 # everything (this repo, plus private/ when present)
python3 tools/verify.py --run hermes    # runs whose folder name contains "hermes"
python3 tools/verify.py --public        # this repo's entries only
```

Tests: `.venv/bin/python -m unittest discover -s lib/py/tests`, `node --import tsx --test lib/ts/test/*.test.ts`,
`(cd lib/rs && cargo test)`, `python3 -I proxy/test_recorder.py`. The native chess harness has its own (no
recordings): `.venv/bin/python -m unittest discover -s harnesses/chess-legal-first/0.7.7/tests` (needs
`python-chess` in the venv) and `pnpm chess:test`.

## Entries

43 entries: 25 coding agents recorded on Terminal-Bench 2.1 through KIT's KI-Toolbox (`glm-5.3-flash`), and 18
specialized harnesses recorded through OpenRouter (the same model) on task sets of their own kind. Recordings are
the rec1 run's (smoke plus ten tasks) and, for some entries, a compaction run. Each entry stays under its original's
licence (`LICENSES.md`).

| Entry | Version | Original | Kind | Runner | Licence | rec1 recordings |
|---|---|---|---|---|---|---|
| [agentlab](harnesses/agentlab/0.4.2/) | 0.4.2 | AgentLab (ServiceNow) | browser | Python | Apache-2.0 | 11 |
| [aide](harnesses/aide/0.2.2/) | 0.2.2 | AIDE (Weco AI) | ML engineering | Python | MIT | 11 |
| [aider](harnesses/aider/0.86.2/) | 0.86.2 | Aider | coding | Python | Apache-2.0 | 11 |
| [browser-use](harnesses/browser-use/1.0.12/) | 1.0.12 | browser-use | browser | Python | MIT | 11 |
| [chatdev](harnesses/chatdev/2.2.0/) | 2.2.0 | ChatDev (OpenBMB) | multi-agent | Python | Apache-2.0 | 11 |
| [cline](harnesses/cline/3.0.75/) | 3.0.75 | Cline CLI | coding | TypeScript | Apache-2.0 | 11 |
| [code-puppy](harnesses/code-puppy/0.0.971/) | 0.0.971 | Code Puppy (with code-puppy-plugins) | coding | Python | MIT | 11 |
| [codex](harnesses/codex/0.162.1/) | 0.162.1 | OpenAI Codex CLI | coding | Rust | Apache-2.0 | 11 |
| [continue-cli](harnesses/continue-cli/1.5.47/) | 1.5.47 | Continue CLI (`cn`) | coding | TypeScript | Apache-2.0 | 11 |
| [dbgpt](harnesses/dbgpt/0.8.3/) | 0.8.3 | DB-GPT | data / SQL | Python | MIT | 12 |
| [deerflow](harnesses/deerflow/2.2.0/) | 2.2.0 | DeerFlow (ByteDance) | deep research | Python | MIT | 11 |
| [dr-tulu2](harnesses/dr-tulu2/9ef5fd0/) | 9ef5fd0 | DR Tulu 2 (AI2) | deep research | Python | Apache-2.0 | 11 |
| [dsh](harnesses/dsh/0.2.2-rc.1/) | 0.2.2-rc.1 | DeepSeek dsh | coding | TypeScript | MIT | 11 |
| [fx](harnesses/fx/0.0.16/) | 0.0.16 | fx | coding | Python | Apache-2.0 | 11 |
| [gemini-cli](harnesses/gemini-cli/0.71.1/) | 0.71.1 | Google Gemini CLI | coding | TypeScript | Apache-2.0 | 11 |
| [goose](harnesses/goose/1.61.1/) | 1.61.1 | Goose (Block) | coding | Rust | Apache-2.0 | 12 |
| [gpt-researcher](harnesses/gpt-researcher/3.8.0/) | 3.8.0 | GPT-Researcher | deep research | Python | Apache-2.0 | 11 |
| [hermes](harnesses/hermes/0.22.6/) | 0.22.6 | Hermes Agent (Nous Research) | coding | Python | MIT | 11 |
| [kilo](harnesses/kilo/7.8.32/) | 7.8.32 | Kilo CLI | coding | TypeScript | MIT | 11 |
| [kimi-code](harnesses/kimi-code/2.2.0/) | 2.2.0 | Kimi Code (Moonshot AI) | coding | TypeScript | MIT | 11 |
| [little-coder](harnesses/little-coder/1.20.0/) | 1.20.0 | little-coder | coding | TypeScript | Apache-2.0 | 11 |
| [mimo-code](harnesses/mimo-code/0.1.17/) | 0.1.17 | MiMo Code (Xiaomi) | coding | TypeScript | MIT + use restrictions | 11 |
| [mini-swe-agent](harnesses/mini-swe-agent/2.4.6/) | 2.4.6 | mini-swe-agent | coding | Python | MIT | 11 |
| [minimax-code](harnesses/minimax-code/0.7.10/) | 0.7.10 | MiniMax Code | coding | TypeScript | MIT | 11 |
| [mistral-vibe](harnesses/mistral-vibe/3.1.5/) | 3.1.5 | Mistral Vibe | coding | Python | Apache-2.0 | 11 |
| [nod](harnesses/nod/0.10.11/) | 0.10.11 | Nod (n8n) | assistant | TypeScript | Apache-2.0 | 11 |
| [omp](harnesses/omp/19.2.1/) | 19.2.1 | omp | coding | TypeScript | MIT | 12 |
| [open-deep-research](harnesses/open-deep-research/1b7d2e8/) | 1b7d2e8 | Open Deep Research (LangChain) | deep research | Python | MIT | 18 |
| [openclaw](harnesses/openclaw/2026.11.1/) | 2026.11.1 | OpenClaw | coding | TypeScript | MIT | 11 |
| [opencode](harnesses/opencode/2.2.7/) | 2.2.7 | OpenCode | coding | TypeScript | MIT | 11 |
| [openhands-sdk](harnesses/openhands-sdk/1.64.1/) | 1.64.1 | OpenHands software-agent-sdk | coding | Python | MIT | 11 |
| [pi](harnesses/pi/1.5.2/) | 1.5.2 | pi | coding | TypeScript | MIT | 10 |
| [pine](harnesses/pine/0.85.0/) | 0.85.0 | pine | event assistant | TypeScript | MIT | 12 |
| [pr-agent](harnesses/pr-agent/0.51.0/) | 0.51.0 | PR-Agent | code review | Python | MIT | 11 |
| [prime-agent](harnesses/prime-agent/0.10.5/) | 0.10.5 | Prime Agent (Prime Intellect) | coding | Rust | MIT | 11 |
| [prospero](harnesses/prospero/0.24.0/) | 0.24.0 | Prospero | coding | Python | Unlicense | 11 |
| [qwen-code](harnesses/qwen-code/0.25.2/) | 0.25.2 | Qwen Code | coding | TypeScript | Apache-2.0 | 11 |
| [rd-agent](harnesses/rd-agent/1.0.0/) | 1.0.0 | R&D-Agent (Microsoft) | ML engineering | Python | MIT | 12 |
| [stagehand](harnesses/stagehand/4.5.0/) | 4.5.0 | Stagehand (Browserbase) | browser | TypeScript | MIT | 11 |
| [storm](harnesses/storm/1.1.1/) | 1.1.1 | STORM (Stanford OVAL) | deep research | Python | MIT | 12 |
| [swe-agent](harnesses/swe-agent/3ea751c/) | 3ea751c | SWE-agent | coding | Python | MIT | 11 |
| [trae-agent](harnesses/trae-agent/e839e55/) | e839e55 | Trae Agent (ByteDance) | coding | Python | MIT | 11 |
| [vanna](harnesses/vanna/2.0.2/) | 2.0.2 | Vanna | data / SQL | Python | MIT | 12 |

### Native harnesses

Not rebuilds: harnesses written on Fausth itself, kept here as working examples. They have no original to record,
so `tools/verify.py` doesn't cover them; their own tests do.

| Entry | Version | What | Runner | Licence |
|---|---|---|---|---|
| [chess-legal-first](harnesses/chess-legal-first/0.7.7/) | 0.7.7 | one chess move behind two `pre_tool` gates (observe, then the legal moves); Fausth spec §2's example up to 0.7.7, with its python-chess tools and its browser host (chess.js twin) | Python, browser (TypeScript) | MIT |

## The site

`site/` draws every entry in one diagram grammar: the model, its tools, the places the harness steps in (amber),
and for multi-part entries the program and the other models around it. Click a part to see its data: the prompt,
tool schemas, hooks, limits and the atlas's numbers. It is a static page with no build step; `tools/site/build.py`
writes its data from the harness files and the atlas, and `tools/site/SKILL.md` documents the grammar and how to
add an entry. Its Draw page draws any harness from a small JSON map, Fausth or not; `site/draw.md` is the
spec to hand an agent. Locally: `.venv/bin/python tools/site/build.py`, then `python3 -m http.server -d site`.

## Private collections

Some rebuilt harnesses can't be published (their originals aren't open source, or their licence doesn't fit this
repository). They are kept in a separate private collection that is checked out inside this repo as `private/`
(git-ignored here) with the same layout (`private/harnesses/`, `private/runs/`, `private/research/`,
`private/docs/`). `tools/verify.py`, the runner library and the atlas find entries in both; an entry moves between
the two by moving its folders. See `CONTRIBUTING.md`.

## Licence

Mouseion's own code is MIT (`LICENSE`). Each entry under `harnesses/` and `research/` carries texts and logic of its
original and stays under the original's licence; `LICENSES.md` lists them.
