# Prospero: versions and research (2026-12-10)

Prospero (github.com/skeeto/prospero, Chris Wellons; public domain, The Unlicense) is a single-file C++ coding
harness for small models: a GUI chat window first, plus a batch mode. Specialized round 2, batch 4 (decision 35).

| | |
|---|---|
| Latest release | **0.24.0**, 2026-12-05, tag `v0.24.0`, commit `9a6106a22ee4a708ea6bbc6b0d0647b731327db7` (the survey's pin; nothing newer on 2026-12-10) |
| Linux asset | `prospero-0.24.0-linux-x86_64.tar.gz`, sha256 `89ffa830d6a3fb7966ed9083ce7e9e25994b19c636eceaf5fd59d61edfe993a0`; one static-ish binary, needs glibc ≥ 2.34 |
| Endpoint | `[endpoint <name>]` in `~/.config/prospero/prospero.ini` (`url`, `key = env:VAR`, kind openai by default); per-model `[model <id>]` sections (`effort`, `effort_as`) |
| Batch mode | **yes**: `prospero run [-C DIR] [-e EP] [-m MODEL] [-c FILE] [--state DIR] PROMPT` runs one turn, prints JSON lines, exits 0 done / 1 error / 3 budget / 130 cancelled / 2 usage. No window, no X server: checked in a container without one. Xvfb is not needed. |
| Wire | OpenAI Chat Completions, streamed (`harnesses/prospero/0.24.0/wire.py`) |

How it was studied: the release binary run against a scripted endpoint in a container with no network
(`harnesses/prospero/0.24.0/checks/pc/`: `fakeprov.py` logs every request's bytes), plus the source at the tag
(`provider.cpp`, `tools.cpp`, `engine.cpp`). Files here:

| File | What |
|---|---|
| `prompt-assembly.md` | the system prompt: systemprompt() and the session prefix, its host values |
| `system-prompt-0.24.0.txt` | the prompt as sent in `/app` with an `AGENTS.md` ("Use tabs.") |
| `system-prompt-0.24.0-noinstructions.txt` | the prompt as sent in `/work` without instructions |
| `tools-0.24.0.json` | the 17 tools as sent |
| `request-assembly.md` | headers, body, messages, reasoning, call ids, argument text |
| `example-request-0.24.0.json` | a whole request body |
| `tool-results.md` | shell results, the validator, unknown tools, the repeat guard, nudges, notices |
| `side-calls.md` | requests besides the chat: the model listing; no title in `run` |
| `compaction.md` | when Prospero compacts (never here) |
| `memory.md` | the project memory, MEMORY.md, instructions files |
| `harbor.md` | how Terminal-Bench runs it (our own wrapper) |
