# PR-Agent 0.51.0

> **Licence and attribution.** This entry is derived from PR-Agent 0.51.0 (MIT; Copyright (c) 2026 The PR Agent). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Specialized round 2, batch 1 (decision 35): the code-review entry. A harness that is **not a loop**: each command is
one request rendered from Jinja2 templates over a token-aware diff of the pull request. Rebuild on Fausth **0.7.5**,
2026-12-10. Research: `research/pr-agent-versions/` (start with `prompt-assembly.md`). Run:
`runs/2026-12-10-pr-agent-rec1/`.

```
# the static check (PR-Agent's Python: a 3.12 venv from runs/2026-12-10-pr-agent-rec1/requirements-lock-py312.txt;
# world: runs/2026-12-10-pr-agent-rec1/world/, the bundles; tasks.json beside it)
.venv/bin/python harnesses/pr-agent/0.51.0/checks/first_check.py <pr-agent python> <world dir> <scratch dir>
# replay a recording with its world log
.venv/bin/python harnesses/pr-agent/0.51.0/run.py replay <recording.jsonl> --world <world.jsonl>
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/first_check.py`, 18 lines): 13 scenarios run through **PR-Agent's own code**
  (sockets blocked, a scripted stub, `checks/pra_side.py`), the 11 tasks with all their commands plus `errors` (a
  503 and an empty answer, each resent) and `badyaml` (a review reply that isn't YAML: the command fails, no further
  request), replay token- and wire-identical with every request byte-identical, 0 socket attempts; `prompts.yaml` and
  `languages.yaml` are what the build scripts make from PR-Agent's own templates and settings; a one-byte change in a
  request and in a recorded diff is each caught. Same result with the release-date lock (openai 3.62.0) and an
  unpinned install (openai 3.66.0).
- **Recorded** 2026-12-10 on OpenRouter (`z-ai/glm-5.3-flash`, effort high): smoke + 10 tasks, 25 requests (24
  commands, one review resent after PR-Agent's timeout). **11 of 11 recordings token- and wire-identical**, every
  request byte-identical (`tools/verify.py --run pr-agent-rec1`; `runs/2026-12-10-pr-agent-rec1/README.md`).
- `live` (run.py `--repo`) exists for completeness; never run against an endpoint.

## What PR-Agent sends

One non-streamed Chat Completions request per command: `{"model","messages":[system,user],"temperature":0.2,
"reasoning_effort":"high"}`, compact JSON with raw UTF-8, through LiteLLM's OpenAI provider and `AsyncOpenAI`.
`review` and `improve` (an alias since 0.51) send the reviewer prompt over a diff with line numbers; `describe` the
description prompt over the plain diff; `ask` the questions prompt. The reply is parsed and written out; nothing goes
back to the model.

## How it maps to Fausth

| PR-Agent | Fausth 0.7.5 | Runner |
|---|---|---|
| the command (`/review` …) | the engine's user message (never sent) | `run.py` starts one engine run per command |
| the templates and the settings' constants | the `command` hook's `with` (`prompts.yaml`, `checks/build_yaml.py`) | — |
| rendering (Jinja2, sandboxed, strict) | `pre_request` hook `command` → `replace_context {messages: [user], system}` | `render()` (gap 1) |
| choosing the template, the per-PR values | — | `command_values()`, `prdiff.py` (gaps 2, 3) |
| the diff (filters, sorting, extension, hunks, notices) | — | `prdiff.py`, from the world log (gap 3) |
| the date | host value | from the world log's `command` entry (gap 5) |
| temperature, reasoning effort | — (§9.5: sampling is the host's) | `WireConfig` |
| resends (tenacity) | `attempts` in the log | `wire.send` (gap 4) |
| YAML parsing, output files | — (no request follows) | — |

Runner code: `prdiff.py` 583 lines (the provider's answers to files, languages, description, the diff), `run.py` 250
(host, templates, replay), `wire.py` 108.

## Gaps: where Fausth and PR-Agent part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **Jinja2 templates.** The prompts are Jinja2 (`{% if %}`, loops, filters such as `trim`); Fausth's `${NAME}` and line `${if}` can't render them | host renders `with.<command>` (as mini-swe-agent's) | yes |
| 2 | **One file, several prompts by command.** Which template a run uses depends on the command; the per-PR values (title, branch, description clipped to 500 o200k tokens, language, counts) are computed by host code | the hook's handler picks `with.<command>`; `command_values()` | yes |
| 3 | **The diff as the main input.** About 580 lines of provider and diff logic (ignore globs, language filter, sort, `extend_patch` with dynamic context, hunks with line numbers, deleted-file notices) produce one variable | host code over the world log | yes (full-diff path; compression NotCovered) |
| 4 | **The retry policy** (429/5xx/connection up to 4 more; another error or an empty answer one more; never on 4xx) | `wire.send` | yes (`errors` scenario) |
| 5 | **The date** in the review prompt (`datetime.now()`) | host value from the world log | yes |
| 6 | **Random nonces** (the review's prompt-boundary markers, fresh each run) rendered but never in a request for the local provider | placeholders; the host refuses a request containing one | yes (by absence) |
| 7 | **The command's end is the reply.** One request, then the run ends whatever the reply says; a failing reply (bad YAML) ends the command too | the engine run ends after one text reply | yes |

## For the user

Decisions the files take conservatively; each is the user's to change.

1. **`fallback_models = []`** (PR-Agent's default is `["gpt-6-luna"]`). With the default, a failed request would be
   sent again to a model the proxy doesn't route. Recommendation: keep `[]`.
2. **Compression and multi-call never exercised.** Every task's diff is far below `max_model_tokens` 256,000
   (`custom_model_max_tokens` 1,048,576 clamped). The copy refuses a diff that would need compression (NotCovered).
   A later run could lower `config.max_model_tokens` (for example to 8,000) on 2–3 tasks to exercise and port
   `pr_generate_compressed_diff`. Recommendation: only if a later round needs it.
3. **The world holds only the changed files**, not each repository's full tree: the language percentages and
   `AGENTS.md` lookup see those files only. Same request shape; the main language may differ from what PR-Agent
   would see in the full repository.
4. **`improve` is `review`** in 0.51 (the same request byte for byte); the run covers it on 5 tasks as asked, but it
   adds no new request shape. The old suggestion prompt (`pr_code_suggestions`) is gone from 0.51.
5. Not covered: commands beyond review, improve, describe, ask; hosted providers (GitHub, GitLab, Gitea), which add
   the PR's real title, description and comments; `gfm_markdown` forms of describe (diagram, file walkthrough).

## Licence

PR-Agent is MIT-licensed; `prompts.yaml` and `languages.yaml` copy its text, `prdiff.py` and `wire.py` port its code:

```
MIT License

Copyright (c) 2026 The PR Agent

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
