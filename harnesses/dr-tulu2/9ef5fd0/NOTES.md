# DR Tulu 2 9ef5fd0

> **Licence and attribution.** This entry is derived from DR Tulu 2 (AI2) 9ef5fd0 (Apache-2.0; © the DR Tulu 2 authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

allenai/dr-tulu2 at `9ef5fd0db83cdd7b2c69f9670bd4bfc9e39c8c0a` (main, 2026-12-03; Apache-2.0, © 2026 Allen Institute
for AI), the evaluation client of a trained deep-research model: **one budgeted tool loop (search + a web terminal
over a local BM25 corpus) driven by a model trained on it.** Static rebuild on Fausth **0.7.5**, 2026-12-10.
Research: `research/dr-tulu2-versions/`. Run: `runs/2026-12-10-dr-tulu2-rec1/`.

```
# the static check (the checkout is optional: it checks harness.yaml against build_yaml.py's output)
.venv/bin/python -I harnesses/dr-tulu2/9ef5fd0/checks/first_check.py [<dr-tulu2 checkout>]
# replay a recording with its world log (default: <recording>.world.jsonl)
.venv/bin/python harnesses/dr-tulu2/9ef5fd0/run.py replay recordings/openrouter/<trial>.jsonl
# harness.yaml from DR Tulu's files
python3 -I harnesses/dr-tulu2/9ef5fd0/checks/build_yaml.py <checkout> [--max-tool-calls 20]
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/first_check.py`): DR Tulu's own client in its image against a scripted model
  (`checks/mock_model.py`) and DR Tulu's own service over the BrowseComp-Plus corpus; 6 of 6 requests byte-identical
  (two searches, browse | head, a 404 fetch with three tries and the asset id in the error, a cached page, malformed
  arguments plus an unknown tool in one reply, a final answer with `reasoning_details` only); a one-byte change in a
  request and in a service answer are each caught.
- **Recorded:** smoke + 10 BrowseComp-Plus questions on `z-ai/glm-5.3-flash`, 2026-12-10: all 11 replay
  TOKEN- and WIRE-IDENTICAL, 103 of 103 requests byte-identical (`runs/2026-12-10-dr-tulu2-rec1/README.md`).
- `live` exists, its tools refuse (Mouseion never runs a live world from its runners); never run.

## What DR Tulu sends

See `research/dr-tulu2-versions/request-assembly.md`. Every request is a non-streaming
`POST <model-url>/v1/chat/completions` by `AsyncOpenAI` 2.54.0 (Verifiers' Chat Completions client, after the
launcher's client swap), compact JSON with non-ASCII raw, keys `model, messages, temperature, top_p,
max_completion_tokens, presence_penalty, repetition_penalty, top_k, min_p, tools`. Messages: system, the question,
then assistant messages with `content` (null when empty), `tool_calls` (null when none; arguments as sent) and
`reasoning_content`, and one tool message per call.

## How it maps to Fausth

| DR Tulu | Fausth 0.7.5 | Runner |
|---|---|---|
| system prompt, question, two tools | `harness.yaml` (`checks/build_yaml.py` from DR Tulu's files): prompt, tools with Verifiers' schemas, `request.max_tokens: 32768`, `argument_text: as_sent`, `check_arguments: none` | `wire.body` (key order, `strict: true`, sampling) |
| calls run in order, errors as `f"{e}"` | the engine's loop; `texts.tool_error: "{error}"`, `malformed_arguments: "{parse_error}"` | `tools.py` (the service's raw answers rendered as DR Tulu does) |
| budget check, parse errors (not counted) | `pre_check` hook `drtulu_check` (`reject` with the texts in `with`) | `Rollout._check` |
| notices appended to the tool message | `post_tool` hook `drtulu_budget` (`replace` with `wrap: false`, Fausth 0.7.6; templates in `with`) | `Budget.finish_text` (gap 1) |
| stop conditions on each reply | `post_response` hook `drtulu_stop` (`end`) | `Rollout.call("drtulu_stop")` |
| unknown tool `'<name>'`, counted | `texts.unknown_tool: "{host}"` | `Rollout.host_text` (gap 5) |
| SDK resends (10), overlong prompt, 3 rollout attempts | none (host) | `run.py replay` (`replays.Stream`, a new Fausth run per attempt) |

## Gaps (one line each; SPEC-DIFF.md has them in full)

| # | Gap | Stand-in |
|---|---|---|
| 1 | `post_tool` `replace` is always wrapped; DR Tulu appends notices to the tool message as it is | `wrap: false` (Fausth 0.7.6; before: the wire took the wrapper off) |
| 2 | a tool-call budget whose excess calls get a text (not the end of the run), counting parsed calls only | `pre_check` handler with its own count; `limits` out of reach |
| 3 | notices at thresholds of summed `usage` tokens and of turns | `post_tool` handler with the counters |
| 4 | stop rules on a reply from those counters | `post_response` `end` from a handler (fits 0.7.5; the counts are host state) |
| 5 | unknown tools skip `pre_check` and `post_tool`, so the budget logic for them lives in `{host}` | `host_text` |
| 6 | rollout retries (a new attempt after a model error) | the runner, a new run per attempt |
| 7 | `content: null` vs "" and `reasoning_content` as read aren't in the log | `wire.extras` |

Not a Fausth gap: the **client swap** (`runs/…/drtulu_run.py`): DR Tulu's evaluation client posts token ids to
its own vLLM server (`/inference/v1/generate`, renderer `qwen3.5`); on OpenRouter it runs with prime-rl's
`EvalClientConfig`, Verifiers' Chat Completions client. The rebuild copies that client.

## Licence

DR Tulu 2, Verifiers, prime-rl and literegistry-tool-client are Apache-2.0; `harness.yaml`'s prompts and tool texts
and the ports in `run.py`, `wire.py` and `tools.py` carry the notice in their headers.
