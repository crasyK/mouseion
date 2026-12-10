# Trae Agent (main e839e55): the model-facing layer

Phase 1 of Mouseion's round-8 entry (`docs/briefs/new-entry.md`; `plan-automation.md` §5 round 8: a Python runner),
done 2026-11-26 from source and from Trae's own code run offline. Scope: what Trae Agent sends to the model endpoint
(and anywhere else) in a headless single-task run as Harbor 0.27.0's `trae-agent` adapter starts it
(`trae-cli run --config-file … --working-dir . … --console-type simple '<task>'`), Terminal-Bench, an
OpenAI-compatible endpoint. **No Trae agent loop ran against any endpoint and no model was called:** `trae-cli`
ran in a network jail against a local scripted stub (`drivers/`); every tool call was scripted (file views, two fixed
`echo` commands). Fausth is **0.7.0** for everything said about a rebuild.

**Two findings change what an entry can be** (details below, decisions under "For the user"):
1. **Harbor's install of Trae fails today.** The adapter installs from git without a lockfile, so uv resolves the
   newest dependencies: pydantic 2.14.4 removed a private function that Trae's pinned `mcp==1.12.2` imports, and
   `trae-cli --help` (the adapter's install check) dies with an `ImportError`.
2. **`openai/<model>` means the Responses API.** Trae's `openai` provider calls `client.responses.create`
   (non-streaming), and Harbor maps `openai/…` to it even with `--api-format openai_chat_completions`. KIT doesn't serve
   Responses. Chat Completions comes only through Trae's other OpenAI-compatible providers (`openrouter`, `doubao`):
   Harbor's `openrouter/<model>` does that.

## Sources

**Canonical repo:** https://github.com/bytedance/trae-agent (Python ≥ 3.12, hatchling). **No tags, no releases;** the
default branch `main` was last pushed 2026-02-05 (dormant since). `pyproject.toml` says version `0.1.0`.

| Item | Identity |
|---|---|
| Commit | `e839e559ac61bdd0e057c375dd1dee391fee797d` (main, 2026-02-05 11:21 UTC, "fix(openai): persist tool outputs in message history (#369)") |
| Archive | `https://codeload.github.com/bytedance/trae-agent/tar.gz/e839e559ac61bdd0e057c375dd1dee391fee797d`, sha256 `4d5e918ca543d983fd07c5cdee5802de65fb37e05209151e47eac5de59a268a3` |
| What Harbor installs | `uv tool install --python 3.12 "trae-agent[test,evaluation] @ git+https://github.com/bytedance/trae-agent.git@<version>"`; without a `version` (the default) **the branch head at install time**, today `e839e55`. `uv tool install` ignores the repo's `uv.lock`: every dependency resolves to its newest allowed version at install time; uv installs a managed Python 3.12 if none (here 3.12.13) |
| Today's resolution (2026-11-26, uv 0.11.29) | 99 packages: `openai 3.60.0`, `httpx 0.29.0`, `httpcore 1.0.9`, `pydantic 2.14.4`, `pydantic-core 2.50.5`, `anthropic 0.60.0` (capped by Trae), `mcp 1.12.2` (pinned by Trae), `google-genai 3.6.1`, `ollama 0.6.3`, `rich 15.0.0`, `textual 8.2.8`: **`trae-cli` fails to import** (`cannot import name 'eval_type_backport' from 'pydantic._internal._typing_extra'`, from `mcp/server/fastmcp/utilities/func_metadata.py`) |
| The repo's `uv.lock` | `openai 1.86.0`, `httpx 0.28.1`, `pydantic 2.11.5`, `pydantic-core 2.33.2`, `anthropic 0.54.0`, `mcp 1.12.2` (110 packages with both extras): **runs**. Used for every capture below ("env lock") |
| Resolution as of the last commit | `uv pip compile --exclude-newer 2026-02-05T12:00:00Z`: `openai 2.16.0`, `httpx 0.28.1`, `pydantic 2.12.5`, `pydantic-core 2.41.5`, `anthropic 0.60.0` (106 packages): **runs** ("env feb") |
| Harbor | `harbor==0.27.0`, `harbor/agents/installed/trae_agent.py` (`harbor.md`); its commands captured with a stand-in environment (`drivers/harbor_cmd.py`) |
| The board | no Trae Agent row; no ground truth |

**What the SDK version does to the bytes** (same Trae code, same inputs; `drivers/sdk_order.py`, runs t1/t1f, t2/t2f):

| | openai 1.86.0 (lock) | 2.16.0 (feb) | 3.60.0 (today; SDK alone, Trae can't start) |
|---|---|---|---|
| Chat Completions body keys | `messages, model, max_tokens, n, temperature, tools, top_p` | same, **bodies byte-identical** | `model, messages, max_tokens, n, temperature, tools, top_p` |
| Responses body keys | `input, model, max_output_tokens, temperature, tools, top_p` | `input, max_output_tokens, model, …` | `model, input, max_output_tokens, …` |
| Headers | `User-Agent: OpenAI/Python 1.86.0`, `X-Stainless-*` capitalised, `Authorization` after the Stainless headers | same order and case, version 2.16.0 | lower-case names, `authorization` right after `Connection` |

Everything inside the messages/input and tools is the same in all three (Trae builds those dicts itself; httpx writes
them compact with raw UTF-8).

## Licence

MIT (`LICENSE`): `Copyright 2025 ByteDance Ltd. and/or its affiliates`; source files carry `SPDX-License-Identifier:
MIT`; one function (`remove_patches_to_tests`) is Apache-2.0 from aider-swe-bench (not model-facing). Prompt, tool
and error texts in this folder are ByteDance's; keep this notice with them:

```text
Copyright 2025 ByteDance Ltd. and/or its affiliates
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## Method (offline)

- The same jail as Crush's (`drivers/netjail.c`: loopback and Unix sockets only; DNS through `sendto`/`sendmsg` and
  `write`/`writev` parsed and refused; systemd-resolved's and D-Bus's sockets refused). Every jail log was empty
  apart from the exit line: Trae makes no outside connection of its own.
- The recording stub `drivers/mstub.py` answers both routes non-streaming from a script.
- `drivers/trae_prep.py` writes Harbor's `trae_config.yaml` (as `harbor_cmd.py` captured it: `yaml.dump(…,
  sort_keys=False)`) with the stub's base URL, `drivers/trae_run.sh` runs Harbor's command line in a scratch folder
  (`TRAE_ENV=lock|feb|today` picks the install).
- Installs in the scratch folder only (`UV_TOOL_DIR`, `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, 4 downloads at once);
  Trae's `~/.trae-agent` went to the scratch `HOME`.

| Run | Shows |
|---|---|
| t1 (`openai`, lock), t1f (feb) | Responses route: three requests (calls of all four kinds and an unknown tool → text-only reply → `task_done`) |
| t2 (`openrouter`, lock), t2f (feb) | the same on Chat Completions |
| t3 (`openrouter`), t4 (`openai`) | compact argument text with non-ASCII and reordered keys; a mixed-case tool name; stderr; unparseable arguments end the run |
| sdk-lock/feb/today | one request per route through each SDK version, to compare key order and headers |
| Harbor captures | the adapter's install, config and run commands for `openai/…` (default and `--api-format openai_chat_completions`) and `openrouter/…` |

`drivers/pyjson_check.py` (without its U+2028 rule, which doesn't apply to Python) reproduces the captured bodies:
the bytes are `json.dumps(obj, ensure_ascii=False, separators=(",", ":"))` (httpx 0.28's JSON writer).

## Files

| File | What |
|---|---|
| `system-prompt-0.1.0-e839e55.txt` | the system message (3,736 chars; no host values) |
| `first-messages-0.1.0-e839e55.txt` | the user message template: `[Project root path]:\n${CWD}\n\n[Problem statement]: …\n${TASK}\n` |
| `prompt-assembly.md` | the two messages, the nudges, what is fixed |
| `tools-0.1.0-e839e55-responses.json`, `…-chat.json` | the four tools as sent on each route (the schemas differ: strict + nullable on `openai`) |
| `request-assembly.md`, `example-request-0.1.0-e839e55.json` | both routes: keys, parameters, history items, argument text, retries, the bytes |
| `tool-results.md` | result and error texts on each route, caps |
| `side-calls.md` | none (Lakeview off in Harbor's config); retries; the SDK's own retries |
| `compaction.md`, `memory.md` | none; the trajectory file |
| `harbor.md` | the adapter, what breaks, what our wrapper must change, decisions 10–11 applied |
| `drivers/` | `netjail.c`, `mstub.py`, `capture.py`, `trae_prep.py`, `trae_run.sh`, `sdk_order.py`, `harbor_cmd.py`, `extract_trae.py`, `pyjson_check.py`, the three constraint files |

## What Trae Agent sends (short)

One **non-streamed** request per step. Two messages to start: a fixed system prompt (a SWE-bench bug-fixing brief
with a `sequential_thinking` guide; no host values) and a user message with the project root and the task. Four
tools in the config's order: `bash`, `str_replace_based_edit_tool`, `sequentialthinking`, `task_done`. Sampling as
Harbor sets it: `temperature 0.7`, `top_p 0.95`, 16,384 output tokens; **no effort, no streaming, no reasoning sent
back**. On the Responses route (`openai`): `input` items appended as the replies come — the reply's `function_call`
items with their streamed `arguments` text unchanged, `status` and `id`, then the reply's text as an assistant
`message` (after its calls), results as `function_call_output` (`result` + `\nError: <stderr/error>`, stripped);
tools `strict: true` with every parameter required and optional ones nullable. On the Chat Completions route
(`openrouter`): `{"role","content","tool_calls"}` assistant messages with **`content: ""` when the reply had no
text** and the arguments **re-serialised by Python's `json.dumps` with its defaults** (`", "`/`": "`, ASCII escapes),
tool messages `{content, role, tool_call_id}` (`result\n` + `Tool call failed with error:\n<error>`, stripped). A
reply without calls gets the user message `It seems that you have not completed the task.`; `task_done` ends the run;
unparseable arguments end it with an error. Nothing else is sent: no title, no probe, no summary.

## Rebuild notes (for phase 2, Fausth 0.7)

**What will be hard:**

1. **Choosing the wire** (README top, "For the user" 1–2): the Responses route needs Mouseion's proxy translation
   (plan step 7, as for Codex) and a Responses wire module; the Chat Completions route goes through
   `openrouter`, which is not "as Harbor starts it" for `openai/…` but is what Trae sends to any OpenAI-compatible
   endpoint it calls through that provider.
2. **A fourth argument-text form** on the Chat Completions route: Python's `json.dumps(json.loads(text))` with
   default settings — the model's key order, `", "` and `": "`, `\uXXXX` for every non-ASCII character, Python's float
   text (`1.0` stays `1.0`, `1e5` becomes `100000.0`). Captured (t3): `{"command":"echo ü-ok; …"}` went back as
   `{"command": "echo ü-ok; …"}`. Not one of 0.7's three (`model_order`, `sorted_ascii`, `as_sent`). The
   Responses route is `as_sent`.
3. **Tool-name normalisation before lookup:** the executor lower-cases the name and removes `_`, so
   `Str_Replace_Based_Edit_Tool` and `sequential_thinking` (the system prompt's own spelling) run the real tools; the
   history keeps the model's spelling. That is the "Tool-name aliases" row with a rule instead of a list.
4. **Unparseable arguments end the run** (the client's `json.loads` raises inside the step; the step is recorded as
   an error and the loop stops): a `post_response` `end`, with Trae's printed error text only in the trajectory.
5. **The nudge** after a reply without calls is a plain user message appended after the reply (Chat Completions: the
   reply text as an assistant message first; Responses: the reply's message item first): 0.7's `post_response`
   `retry` with `keep_reply: true`, `text`, `wrap: false`. A reply with neither text nor calls: the Chat route still
   appends nothing for the reply (no assistant message) and then the nudge.
6. **`task_done` is checked before any call runs:** if a reply has `task_done` among its calls, the run ends and the
   other calls never run (`llm_indicates_task_completed` precedes `_tool_call_handler`).
7. **Parallel calls** run concurrently (`asyncio.gather`) in one shared persistent bash session: results come back
   in call order, but commands of one reply can interleave in the shell; the replay takes outputs from the recording.
8. Responses route only: **history items carry provider fields back** — each `function_call` item keeps the
   response's `id` (`fc_…`) and `status`; reasoning items of the response are dropped; the reply's text item goes
   after its calls even when the model wrote the text first.
9. **Dependencies decide the bytes**: Chat Completions key order and header names differ between openai 1.x/2.x and
   3.x (table above); the entry must pin the SDK (decision 11).

**Argument text of earlier calls:** Chat Completions route: **Python `json.dumps` defaults** (a new form, below);
Responses route: **`as_sent`**.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How Trae adds to it |
|---|---|
| No schema check at all (Hermes D1, mini M5) | none at all: arguments go to the tool as parsed; missing keys fail inside the tool (`No command provided for the bash tool`); a third harness |
| A hook on the reply before its calls run (in 0.7.0) | the "not completed" nudge (`retry`, `keep_reply`, `wrap: false`); `task_done` → end before calls run; unparseable arguments → end |
| A decision that ends the run (Hermes D3, mini M2) | `task_done` in a reply ends the run before its calls run; unparseable arguments end it with an error; a third harness |
| Argument text as the model sent it (in 0.7.0) | the Responses route is `as_sent` |
| Tool-name aliases (OpenCode O1, Hermes D3) | a normalisation rule (lower-case, `_` removed) for every tool: a third harness |
| Engine texts with JSON-escaped values; the host's text for any engine failure | unknown tool: `Tool 'X' not found. Available tools: ['bash', …]` (a Python list's repr); results wrapped per route (`\nError: ` vs `Tool call failed with error:\n`) |
| Host values in the prompt (in 0.7.0) | only `${CWD}` (the project root, in the user message: `user_prompt` `replace`) |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | Trae | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **Argument text in Python's default `json.dumps` form** | Chat Completions route: every earlier call; also Crush's jsonrepair output | host writes it (`wire`) | a fourth `argument_text` form, `python_default`: `json.dumps(json.loads(text))` with Python's defaults, defined byte for byte as §9.4 defines the others (backed by a recording once Trae runs) |
| **Tool-name normalisation rule** | lower-case, `_` removed, before lookup | `pre_check`/`post_response` `modify` with `tool` | with the alias row: an optional `name_match: exact \| normalized` per harness |
| **Results wrapped differently per error/success** | `result` and `error` joined with `\nError: ` (Responses) or `\nTool call failed with error:\n` (Chat), then stripped | tool stubs return the joined text | none (tool behaviour), note at the tools |
| **Responses-route history items with provider fields** | `function_call` items keep `id`, `status`; message item after calls | host wire | with Codex's rows (review 2): a Responses adapter in the wire |

## For the user

1. **Which wire.** (a) `openai/kit.glm-5.3-flash` as Harbor starts it: Responses API, non-streaming; needs the proxy's
   Responses → Chat Completions translation (plan step 7; built for Codex?) and a Responses wire in the entry;
   tools with `strict: true`. (b) `openrouter/kit.glm-5.3-flash` (Harbor: provider `openrouter`, key in
   `OPENROUTER_API_KEY`, `--base-url` to the proxy, **no** `--api-format`): Chat Completions, served by KIT directly,
   tools without `strict` and with Trae's all-required lists. **Recommendation: (a)** if the proxy's Responses
   translation is ready, since it is how Harbor runs Trae for an OpenAI-style model and the round's other entries are
   "as Harbor starts them"; (b) otherwise. Conservative meanwhile: (a), documented for both.
2. **Dependencies (decision 11: pinned, frozen).** Harbor's unpinned install fails today. Options: (a) the repo's own
   `uv.lock` versions as constraints (`uv tool install -c constraints-uvlock.txt …`; openai 1.86.0); (b) the
   resolution as of Trae's last commit (`--exclude-newer 2026-02-05T12:00:00Z`, or its constraint file; openai 2.16.0);
   (c) today's resolution with only pydantic held back. **Recommendation: (a)**, the versions the project itself
   locked and tested; Chat Completions bytes are the same under (a) and (b) anyway.
3. **Effort: none possible.** Trae's model config has no reasoning setting (an unknown key in `models.*` is a
   `TypeError` at load) and the clients pass no extra body. As with fx (decision 11: "fx runs without effort"), Trae
   runs without effort and the proxy doesn't add it. Confirm.
4. **Sampling as Harbor sets it** (`temperature 0.7`, `top_p 0.95`, `max_tokens 16384`, `top_k 20` unused on these
   routes, `max_retries 10`, `parallel_tool_calls true`, `max_steps 200`): as shipped by the adapter.
5. **Commit:** `e839e55`, the head Harbor installs today; Harbor's `version` option pins it exactly
   (`--ak version=e839e559ac61bdd0e057c375dd1dee391fee797d`).

## Not verified

- No live run; KIT's answers, Responses translation, real tool outputs.
- Lakeview (off in Harbor's config) and MCP (none configured): from source only.
- Bash timeouts (120 s), a restarted session, very long outputs (no cap in `bash`).
- The `doubao`/`ollama`/`azure`/`anthropic`/`google` clients.
