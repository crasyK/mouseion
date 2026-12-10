# SWE-agent: the model-facing layer (round 7, part 1)

Research for a Mouseion entry (brief `docs/briefs/new-entry.md`, phase 1 only), done 2026-11-26 from source. Scope:
what SWE-agent sends to the model endpoint (and anywhere else) in a headless single-task run as Harbor 0.27.0 starts
it (`sweagent run … --env.deployment.type=local --env.repo.type=preexisting`, Terminal-Bench, an OpenAI-compatible
Chat Completions endpoint). Nothing was committed; no command chosen by a model ran; no request reached any endpoint.

## Version: two candidates, the user to confirm

SWE-agent is not on the Harness Leaderboard. Its last release is **v1.1.0** (2025-05-22); `main` has moved on, and
**Harbor's adapter installs `main`, not a release** (it `git clone --depth 1`s the repository unless `--ak version=`
names a branch, tag or commit; `harbor.md` §1). SWE-agent is not on PyPI (the name `sweagent` there is an unrelated
0.0.1 from 2024; `swe-agent` doesn't exist), so a commit is the identity, not a wheel hash.

| | v1.1.0 (last release) | main (what Harbor installs today) |
|---|---|---|
| Commit | `0f3acafacabc0def8cc76b4e48acb4b6cf302cb9` (2025-05-22 12:10 −0400, "Doc: Update changelog") | `3ea751c087f32b16e039a2233dd6eefecef325d5` (2026-07-16 11:21 −0400, "fix: map multimodal subset to sb-cli's swe-bench-m (#1458)") |
| Tree | `4aee5f02835aa322ecfcc0b97e5c2b41e979a79d` | `6cb89148f6a6cc5c4da670a5cec7707f50bb3591` |
| GitHub tarball sha256 | `385d29b3916097ac2ecb7b891dbcfe09c01b6738d38257f153306f0beca68979` (codeload, tag) | `a02724577cde3c7033343efff74184ad33ca783b9f3b81bea90c13f4c47219a4` (codeload, commit) |
| Package version | `sweagent` 1.1.0 | still `sweagent` 1.1.0 (`sweagent/__init__.py`) |
| Distance | | 177 commits after the tag; 222 files changed (+5,952 −33,813, mostly the removed web UI) |

The repository is in maintenance mode (README and Harbor's docstring point to mini-swe-agent); main's last commit is
2026-07-16, nothing since (checked 2026-11-26). **What main changes on the wire** (checked by running both, offline):

| Change on main | Effect |
|---|---|
| `submit`'s parameters `{"type":"object"}` (v1.1.0: `{"type":"object","properties":{},"required":[]}`), #1431 | tools differ by 30 bytes (`tools-1.1.0.json` vs `tools-main-3ea751c.json`) |
| `User-Agent: swe-agent/1.1.0` header (v1.1.0: the OpenAI SDK's `OpenAI/Python 3.59.0`), #1346 | headers only |
| The blocklist works: an action **starting with** `vim`, `make`, `nohup`, `less`, `tail -f`, `python -m venv`, … is refused (v1.1.0 inverted the test, so only exact standalone matches such as `vim` were caught), #1336 | v1.1.0 runs `make test`; main answers "Operation 'make test' is not supported by this environment." and re-asks |
| Command-timeout text gains "Note: A common source of this error is if the command is interactive …", | tool-result text |
| Observation truncation moved into the Jinja template | same bytes (checked) |
| `thinking_blocks` re-sent on assistant messages when the provider returns them | none for KIT (LiteLLM's `openai` provider sets none) |
| `str_replace_editor insert` inserts after the target line (#1416), Python 3.5 compatibility | tool behaviour, not texts |
| `default.yaml` gains `env_variables` (PAGER=cat …, also ToolConfig's default) | shell only, not the prompt |

**Recommendation:** main at `3ea751c` (Harbor's default install, the version with the working blocklist), pinned in the
wrapper with `--ak version=3ea751c087f32b16e039a2233dd6eefecef325d5` (Harbor's clone falls through to
`git fetch origin -- <sha>`). Conservative alternative: `--ak version=v1.1.0` (the tag; note `version=1.1.0` without
the `v` fails all three fetches and the install). Everything below is main unless marked; v1.1.0 differs only as above.

## Dependencies: LiteLLM and what it does to the bytes

Harbor installs `uv pip install /opt/sweagent-repo 'litellm[mcp]'` into a fresh Python 3.12 venv: nothing pinned
(main's own constraint is `litellm>=1.44.12,!=1.82.7,!=1.82.8`; v1.1.0's is bare `litellm`). This research froze the
resolution of 2026-11-25 23:00 UTC, the same as mini-swe-agent's recording run (`uv pip install --exclude-newer
2026-11-25T23:00:00Z`): **litellm 1.111.0, openai 3.59.0** (which uses `httpx2` 2.16.2), httpx 0.28.1, swe-rex 1.4.0,
tenacity 9.2.1, pydantic 2.14.4, jinja2 3.1.6, tiktoken 0.14.0. An install on 2026-11-26 after 07:10 UTC gets openai
**3.60.0** (released that morning): only the `x-stainless-package-version` header differs.

Same messages, other bytes: under litellm 1.111.0 the body's keys come out `model, messages, temperature, tools,
reasoning_effort`; under the board's litellm 1.103.5 with openai 2.54.0 (checked on all 9 requests of the main
scenario) they come out sorted, `messages, model, reasoning_effort, temperature, tools`, with equal JSON and equal
sizes. The same LiteLLM split mini-swe-agent found; the rebuild should share mini's LiteLLM wire module and the run
should freeze the resolution as mini's wrapper does.

## License

MIT, unchanged between the two commits (`LICENSE`; `pyproject.toml`). Quoting SWE-agent's prompts, tool texts or logic
requires this notice:

```text
MIT License

Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao, Karthik Narasimhan, Ofir Press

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

The `str_replace_editor` docstring says it was taken from OpenHands (MIT). SWE-ReX (the shell runtime) is MIT, LiteLLM
MIT, Harbor Apache-2.0.

## Files

| File | What |
|---|---|
| `harbor.md` | how Harbor 0.27.0 installs and starts SWE-agent (captured offline), the config it patches, **two blockers** (cost check, git reset) and what the wrapper must change |
| `prompt-assembly.md`, `system-prompt-main-3ea751c.txt`, `instance-message-main-3ea751c.txt` | the one-sentence system message; the real prompt in the first user message (Jinja, `${WORKING_DIR}`, `${TASK}`) |
| `tools-main-3ea751c.json`, `tools-1.1.0.json` | `bash`, `str_replace_editor`, `submit`, as sent |
| `request-assembly.md`, `example-request-main-3ea751c.json` | the body, cache-control marks that turn messages into part lists for good, the temporary re-ask messages, retries |
| `tool-results.md` | how a call becomes a shell command, the observation templates, the 100,000-character cut, timeouts, the review-then-submit step |
| `side-calls.md` | none to the endpoint; LiteLLM's cost map; the tools' `pip install` inside the task container |
| `compaction.md`, `memory.md` | none |
| `drivers/` | the offline drivers (below) |

## Drivers (offline)

`drivers/swe_side.py` runs SWE-agent's own code: `BasicCLI(RunSingleConfig).get_config(<Harbor's exact args>)` on
the `runtime-effective.yaml` Harbor's patch script makes, `get_agent_from_config`, `DefaultAgent.run`, its
`ToolHandler`, history processors, `LiteLLMModel`, LiteLLM, the OpenAI SDK. Two stand-ins: httpx and httpx2
transports record each request and answer from a scenario (`drivers/swe_scenarios.py`); a fake `SWEEnv` records each
shell command and answers from the scenario (nothing runs; SWE-ReX's own `bash -n` check is stood in by raising its
`BashIncorrectSyntaxError`). Every run under `strace -f -e inject=connect:error=ENETUNREACH` with
`LITELLM_LOCAL_MODEL_COST_MAP=True`; strace logged no connect attempt at all. Harbor's side was captured with
`drivers/harbor_cmd.py`: the `SweAgent` adapter built by Harbor's `AgentFactory` and run against a fake environment
that records each `exec` (Harbor 0.27.0 from PyPI in mini's research venv; also socket- and strace-blocked).

Scenarios: `harbor-default` (Harbor's config unchanged), `main` (calls, a `str_replace_editor` view with an array
argument, no call, two calls, empty output, 120 KB output, a blocked command, a bash syntax error, unparseable
arguments), `submit` (a 30-s timeout, `create`, the review and the final submit), `shapes` (`<think>` in content, a
call with `index`, spaced and `\u`-escaped arguments, `content: null` with vLLM's `reasoning`), `retry` (500 ×3, 429,
500 ×2, then 200), `b400`, `ctx` (a context-length 400). Run on main (litellm 1.111.0), on v1.1.0 (same resolution) and
on main with litellm 1.103.5/openai 2.54.0.

## Findings in one paragraph

SWE-agent sends one unstreamed `POST /v1/chat/completions` per model call and nothing else to the endpoint: body
`{"model","messages","temperature":1.0,"tools","reasoning_effort"}` (litellm 1.111.0 order; Harbor's effort patch sets
`temperature: 1` and `top_p: null`), three tools (`bash`, `str_replace_editor`, `submit`), a one-sentence system
message and the task inside a SWE-bench "PR description" instance template ("I've uploaded a python code repository
…"). History: assistant turns as `{"role","content","tool_calls"}` with `content` `""` for null, the `<think>` block
cut out by LiteLLM, **no reasoning sent back**, the provider's tool calls with their extras and raw argument text;
each tool result `{"role":"tool","content":[{"type":"text","text":"OBSERVATION:\n…"}],"tool_call_id"}`. The
`cache_control` history processor marks the last two user/tool messages with `{"type":"ephemeral"}` and, because it
mutates the history in place, leaves every message it ever marked as a one-part list. Exactly one call per reply is
accepted; anything else (no call, two calls, bad JSON, unknown tool or argument, a blocked command, a bash syntax
error) is answered by a re-ask that adds the failed reply (text only) and an error as a plain user message to that
one request only; three in a row end the run. Nothing compacts; no memory. **As Harbor starts it today, the run ends
after the first reply** (LiteLLM can't price `openai/kit.glm-5.3-flash`, and SWE-agent's default $3 cost limit turns
that into an error), and on a task directory that isn't a git checkout it ends before the first request (its reset
runs `git fetch`); `harbor.md` §4 has the wrapper changes.

## Not verified

- No live run: the shape of KIT's unstreamed replies is taken from mini-swe-agent's rec1 (same LiteLLM path).
- SWE-ReX's real shell (pexpect, PS1 handling, bashlex splitting of multi-line commands, `bash -n`) did not run; the
  observations come from the recordings.
- Which of the 10 Terminal-Bench tasks have a git checkout in their working directory (only `fix-git` and
  `make-mips-interpreter` show git in mini's recordings).
- How the tools' `pip install tree-sitter…` behaves in each task image (`side-calls.md`).

## Rebuild notes (for phase 2)

**Runner:** Python, on mini-swe-agent's pattern: the engine produces the request, a `wire.py` writes SWE-agent's
bytes. It can share mini's LiteLLM layer (key order, the `openai/` prefix strip) but not mini's history writer: mini
re-sends LiteLLM's dump of the reply, SWE-agent rebuilds `{role, content or "", tool_calls}`.

**Argument text: `as_sent`.** Earlier calls go back with the provider's `arguments` string untouched (checked with
spaced, reordered and `\u`-escaped JSON), as in mini. Neither `model_order` nor `sorted_ascii` covers it; it is the
third form already proposed (gaps row "Argument text as the model sent it", into 0.7); SWE-agent is its second
harness.

**What will be hard:**

1. **The re-ask with a temporary history** (`request-assembly.md` §4). A reply with no call, two calls, unparseable
   or unknown-tool or extra-argument calls, a blocked command or a `bash -n` failure is not executed; the next request
   is the kept history plus the failed reply *as text only* and an error as a plain user message, and both vanish from
   every later request whether or not the re-ask succeeds; three in a row end the run. Mini drops the reply and keeps
   the error for good; Hermes repairs; this keeps both, once. Two of the causes (blocklist, `bash -n`) are decided
   after the call is parsed, the second by the environment's shell, so in a replay the runner must learn from the
   recording that a call was refused (the next request has the error instead of a tool result).
2. **Cache marks that change message shapes** (`request-assembly.md` §3): every kept user and tool message becomes a
   one-part list once marked and stays one; the last two carry `cache_control` (inside the part for user, on the
   message for tool); the temporary re-ask messages stay strings. Deterministic, so `wire.py` can apply it; nothing in
   Fausth expresses provider cache marks.
3. **Exactly one call per reply**, a SWE-agent rule (two calls are an error, not two results).
4. **Its own argument check, not a schema check:** JSON object, required names present, no unknown names; types are
   not checked (`"insert_line": "3"` passes and reaches the shell). Fausth's schema check would refuse what SWE-agent
   runs.
5. **Ends from tool output:** `<<SWE_AGENT_SUBMISSION>>` in an observation ends the run; `exit` as the whole action
   ends it without running anything.
6. The observation wrapping (`OBSERVATION:\n`, the empty-output sentence, a different template past 100,000
   characters, the timeout text) belongs in the tool pack; the 100,000-character cut is by Python character count.
7. The environment, not the wire, but the recording run depends on it: the two blockers in `harbor.md` §4, the
   30-s command limit, the blocklist, `//app`.

**Rows of `docs/gaps.md` it adds to:**

| Row | SWE-agent |
|---|---|
| A hook on the reply before its calls run | the re-ask (1): `retry` with the failed reply shown text-only and an error, both transient; 3 in a row → end |
| No schema check at all | (4): names only, no types (third harness after Hermes D1, mini M5) |
| Host values in the prompt | `${WORKING_DIR}` (×3) and `${TASK}`+`\n` in the first user message, as mini's M4 (`user_prompt` `replace`, into 0.7) |
| A decision that ends the run | the submission marker in a tool's output; `exit` (third harness) |
| Argument text as the model sent it | `as_sent` (second harness) |
| Calls left out of later requests | the failed reply's calls never appear (only its text, once) |

**New rows proposed:**

| Need | SWE-agent | Stand-in | Proposal |
|---|---|---|---|
| Transient messages: shown in the next request only | the re-ask's failed reply (text only) and its error | `wire.py` inserts them into one request from the replay's notes | `retry` gets `transient: true` (the nudge and the shown reply are dropped after one request) and `show_reply: none \| text` |
| A call refused after parsing becomes a re-ask, not a tool result | blocklist, `bash -n` | host refuses in the tool stub and signals a retry | `pre_check` decision `retry` with a text (beside 0.7's `modify`) |
| Provider cache marks in the history | `cache_control` on the last two user/tool messages, content as part lists | `wire.py` | custom for now (a wire detail); revisit if Claude Code or another OpenAI-endpoint harness marks too |
| One call per reply | two calls → error re-ask | reply check in the host | `max_calls_per_reply: 1` with the over-limit case going to `post_response` |
