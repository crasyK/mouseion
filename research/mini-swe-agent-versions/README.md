# mini-swe-agent 2.4.6: the model-facing layer

Research for Mouseion's fourth entry (brief `docs/briefs/new-entry.md`), done 2026-11-26 from source. Scope: what
mini-swe-agent sends to the model endpoint (and anywhere else) in a headless single-task run as Harbor 0.27.0 starts
it: `mini-swe-agent --yolo --model=openai/<m> --task=<task> --output=… --cost-limit 0 -c mini -c … --exit-immediately`,
Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. Nothing was committed; no command chosen by a model
ran; no request reached any endpoint (one exception in *Drivers*, below).

## Sources

**Canonical repo:** https://github.com/SWE-agent/mini-swe-agent. **Harbor installs from PyPI**
(`uv tool install … mini-swe-agent==2.4.6`), so the package is the identity:

| What | Value |
|---|---|
| Tag | `v2.4.6` → commit `a83fcae82d2a08f0ee0c688f9d137b3566c097f8` ("Bump version", 2026-07-22 23:11 −0400) |
| Wheel | `mini_swe_agent-2.4.6-py3-none-any.whl`, sha256 `a35463c553ac825c7773b03cfa69cd44958e3af20155dcc5711fdf9e4c67cd54`, uploaded 2026-07-23 03:12 UTC |
| sdist | `mini_swe_agent-2.4.6.tar.gz`, sha256 `0532c8193a763409fa52bb2b5a5d7ac9052dcb1c2cae43945b14b1b7f6ba869a` |
| Wheel vs tag | `src/minisweagent/` at the tag equals the wheel's `minisweagent/` (only the four directory READMEs are not packaged) |
| Latest release | 2.4.6 (PyPI, 2026-11-26): the board's version is the newest |
| Dependencies | unpinned in the package: `litellm!=1.82.7,!=1.82.8,>=1.75.5`, `openai!=1.100.0,!=1.100.1`, `jinja2`, `pydantic>=2`, `tenacity`, … |

**What writes the bytes is mostly not mini-swe-agent.** mini builds the message list; LiteLLM turns it into the request
(and decides which parameters survive), the OpenAI Python SDK and httpx write the body and headers. Harbor's install
doesn't pin them (`--with 'litellm[mcp]' --with orjson --with fastapi`), so they are whatever PyPI has at install
time. This research used the resolution of 2026-11-25 23:00 UTC (`uv pip install --exclude-newer
2026-11-25T23:00:00Z`, Python 3.12.13 as Harbor's `uv python install 3.12` gives it): **litellm 1.111.0** (released
2026-11-25 01:41 UTC), **openai 3.59.0**, httpx 0.28.1, jinja2 3.1.6, tenacity 9.2.1, pydantic 2.14.4. The recording
run's wrapper freezes the same resolution (`harbor.md` §5). The board's trial used **litellm 1.103.5** (its adapter
pinned it) with openai 2.54.0: same messages, other key order (`request-assembly.md` §6).

**Harbor:** `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/mini_swe_agent.py` (1,018 lines), identical
in the PyPI wheel and in the unpacked copy of Hermes's research.

## License

MIT (`LICENSE.md` at the tag; PyPI metadata the same). Copying or quoting its prompts, templates or logic requires this
notice:

```text
MIT License

Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

LiteLLM is MIT (Copyright (c) 2023 Berri AI): the rebuild's `wire.resend` ports a piece of its response handling.
Harbor is Apache-2.0.

## Files

| File | What |
|---|---|
| `harbor.md` | how Harbor 0.27.0 installs and starts mini-swe-agent, the exact command and environment (captured offline), what Mouseion's wrapper changes |
| `prompt-assembly.md`, `system-prompt-2.4.6.txt`, `instance-message-2.4.6.txt` | the system prompt (one sentence) and the first user message (the real prompt: mini.yaml's `instance_template`, Jinja); host values as `${…}` |
| `tools-2.4.6.json` | the one tool, `bash`, as sent |
| `request-assembly.md`, `example-request-2.4.6.json` | the body: key order, parameters, effort, no streaming; history as LiteLLM re-sends it; format errors; retries |
| `tool-results.md` | the observation template, 10,000-character head/tail cut, timeouts, errors, the submit check |
| `side-calls.md` | none to the endpoint; LiteLLM's model-cost-map fetch to GitHub at import |
| `compaction.md`, `memory.md` | none (with what that means on the board) |

## Drivers (offline)

The entry's own `harnesses/mini-swe-agent/2.4.6/checks/mini_side.py` drives mini-swe-agent's real code (config merge
of `run/mini.py`, `get_model`, `get_environment("local")`, `get_agent(default "interactive")`, `agent.run`) with Harbor's
exact `-c` specs, in a venv with the resolution above, run with `python -I` from outside the venv. Two stand-ins:
httpx's transports record every request and answer from a scenario, and `LocalEnvironment`'s `_run` returns scripted
outputs instead of running anything (LocalEnvironment's own exception and submit logic still runs).
`checks/scenarios.py` writes the scenarios. Every driver run is under `strace -f -e inject=connect:error=ENETUNREACH`:
LiteLLM 1.111.0 fetches its model cost map at import through a Rust extension (`litellm.rust_bridge._native`), which a
Python-level socket block does not see. **Before that was known, the first exploratory mini driver run and the two
Harbor command captures (Harbor imports LiteLLM too) blocked only Python sockets, so their cost-map fetches (an
unauthenticated GET of LiteLLM's public JSON on raw.githubusercontent.com) may have gone out**; no model endpoint,
key or task data was involved. All later mini runs were blocked at the system-call level (strace shows only the
blocked DNS lookups).

Harbor's side was captured the same way: the `MiniSweAgent` adapter (and Mouseion's wrapper through it) built with
`AgentFactory.create_agent_from_config` and run against a stand-in environment that records each `exec` and runs
nothing (`harbor.md` §4).

## Ground truth: the board's trial

`data/board-samples/trials/runs/20261018-191100-glm-5-3-flash-full-low-3c31/terminal-bench-2.1/regex-log__TtFeroy`
(local, git-ignored): mini-swe-agent 2.4.6 under the leaderboard's own adapter (`hlb.harbor_ext.agents:HFMiniSweAgent`,
litellm 1.103.5 pinned, a model registry marking the model as reasoning-capable, effort low), GLM-5.3-Flash on the HF
router, 8 requests, Submitted. Its trajectory holds every message and each response as LiteLLM parsed it; its
`hlb-meter.jsonl` holds every request's byte size. Fed through `mini_side.py` (its task, machine, answers and command
outputs; the board adapter's specs), mini-swe-agent reproduces **all 8 request sizes exactly** (4,455; 10,384; 11,902;
12,283; 12,878; 14,366; 17,372; 18,632 bytes) under litellm 1.103.5 and under 1.111.0, so the reasoning and
`provider_specific_fields` of each reply really are sent back. The rebuild replays the 1.111.0 rendition byte for byte.

## Findings in one paragraph

mini-swe-agent sends one unstreamed `POST /v1/chat/completions` per step and nothing else to the endpoint: body
`{"model","messages","tools","reasoning_effort"}` (litellm 1.111.0 order), one tool `bash`, `reasoning_effort` as
Harbor's `--ak reasoning_effort` gives it (LiteLLM 1.111.0 forwards it for an unknown `openai/` model). The system
message is one sentence; the task arrives in a 2.8 KB user message rendered from `instance_template` with the
machine's uname. Its history is the provider's own reply messages as LiteLLM parsed and dumps them (content, tool
calls with the model's raw argument text, `reasoning_content`, `provider_specific_fields`, …, None values dropped),
tool results as `{content, tool_call_id, role}` rendered from a JSON-ish Jinja template (10,000-character cut,
30-second timeout), and, for a reply without a valid bash call, the reply **dropped** and a plain user message with
the format-error template in its place (three in a row end the run). It ends when a command's output starts with
`COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`. No compaction, no memory, no title, no probes; retries re-send the identical
body (OpenAI SDK 2 retries × tenacity 10 attempts).

## Not verified

- No live mini-swe-agent run against KIT: recording run 1 is the real check. In particular **the shape of KIT's
  unstreamed answer with reasoning** (whether the message carries `reasoning_content`, `reasoning`, a
  `provider_specific_fields` with either, `refusal: null`) is inferred from Hermes's unstreamed title answers (no
  reasoning) and KIT's streamed deltas (`reasoning_content`). `wire.resend` covers all these shapes (checked against
  LiteLLM on 21), so whichever KIT sends should replay, but the bytes are unknown until recorded.
- Headers are not compared by the replay (`x-session-id`, `x-stainless-*`, `user-agent: OpenAI/Python 3.59.0`).
- Retries against a real failure (KIT 5xx, a stalled answer under LiteLLM's 3,600-s timeout); the scripted ones match.
- Which LiteLLM a Harbor install without the wrapper's `--exclude-newer` would get on the run's day.
- The Darwin branch of the instance template (Terminal-Bench containers are Linux).
