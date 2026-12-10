# Gemini CLI 0.71.1 on Fausth 0.7.2

> **Licence and attribution.** This entry is derived from Google Gemini CLI 0.71.1 (Apache-2.0; © the Google Gemini CLI authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Status (2026-11-30):** recording run 1 (`runs/2026-11-27-gemini-cli-rec1/`, recorded on the PC that morning): the
smoke and all 10 tasks replay **token-, byte- and wire-identical** (11 of 11, `tools/verify.py --run gemini`), after the
generalist sub-agent was rebuilt (`generalist.yaml`, gap 16: cobol-modernization's `invoke_agent` call ran 12 sub-agent
requests between the main loop's 51st and 52nd). The static check runs the **unpatched** published package
(`@google/gemini-cli@0.71.1`, tarball sha256 `3381cebd…98bc`) as Harbor starts it, offline, through a test instance of
Mouseion's recorder (its generateContent ↔ Chat Completions translation) in front of a KIT-shaped stub: **ALL OK**,
22 recordings, 139 requests byte-identical (main loop, sub-agent, LLM loop checks, web tools' side requests), both
harness files rebuilt equal, one byte caught, an unsent request reported, the research's renders reproduced. Round 4, TypeScript runner. A first attempt was cut off
by the weekly usage limit on 2026-11-26 (it left `checks/capture.py`, `kit_stub.py` and one scenario); this build
started over from those three files, checked against the sources.

Sources: `research/gemini-cli-versions/` (phase 1, 2026-11-26), tag `v0.71.1` (commit `7059de51`), the npm bundle.

## Licence

Gemini CLI is Apache-2.0. The prompt, tool, nudge and side-call texts in `harness.yaml` and the ported logic in
`wire.ts`, `loop.ts`, `tools.ts` are Google's:

```text
Copyright 2025 Google LLC

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
```

## What Gemini CLI sends

One streamed request per step, `POST <base>/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse` with
`x-goog-api-key`, body `{"contents","systemInstruction","tools","generationConfig"}` (the SDK's compact
`JSON.stringify`): a 30.2k-character system instruction, a first user content of two parts (the `<session_context>`
with the locale date, platform, project temp dir, workspace and its directory tree; the task), 15
`functionDeclarations` with `parametersJsonSchema`, and `generationConfig` `{"thinkingConfig":{"includeThoughts":true,
"thinkingLevel":"HIGH"}}` under our wrapper's settings. Model turns go back without their thoughts, the first call of
each with `thoughtSignature: "skip_thought_signature_validator"`, `args` as the parsed object in the model's order;
results are `functionResponse` parts `{id, name, response: {output | error}}` in one user content, `update_topic`'s
first. A reply with no call and no finish reason (first turn), a malformed call, an empty text with `MAX_TOKENS`,
thoughts only, or nothing (first turn) is re-sent up to 4 attempts per turn, after thoughts only or nothing with a
`[System: …]` nudge appended (as a part, or after a synthetic `[Tool execution completed.]` model turn); 429 and 5xx
the same without a nudge; any other error ends the run. Once the stored history grows, old tool outputs are masked
(`<tool_output_masked>` with a saved file whose name ends in a random suffix) and collapsed (2 KB previews past
256 KB): earlier request bytes change. Five identical calls in a row, or chanting text, drop the reply and add
`System: Potential loop detected. …` (after a `[The previous response was interrupted before it completed.]` model
turn; on the first turn the task itself is rolled back); a second detection ends the run. From turn 30, every 10
turns while it fails, an LLM loop check goes to `gemini-3-flash-preview:generateContent` (KIT answers 400 "Model not
found", which Gemini CLI swallows); `google_web_search` and `web_fetch` ask `gemini-3-flash-preview` too and fail the
same way. Nothing is sent after the last reply.

## How it maps to Fausth

| Gemini CLI | Fausth 0.7.2 (this entry) |
|---|---|
| system instruction (host values: package path, home, project temp dir; git section) | `prompt` with `${PKG}`, `${HOME}`, `${PROJECT_TEMP_DIR}` and a `${if GIT_REPO}` block |
| 15 declarations in registry order | `tools` in that order; draft-07's `$schema` (activate_skill) left out, the wire puts it back (gap 14) |
| the session context, a user turn of its own before the task | `session_start` `core_context` with `message: {role: user, group: session}`; its host values filled when the hook fires (0.7.2) |
| the task | the user message (`@` inclusion not modelled, gap 16) |
| `invoke_agent` (the `generalist` sub-agent, LocalAgentExecutor) | the runner binds it to a launched run of `generalist.yaml` (§13.1): the main prompt non-interactive without topic narration + skills, environment context (the workspace tree read again at launch) and the `complete_task` rules; the main tools without update_topic and invoke_agent, + `complete_task`; the prompt as its only user message; the same stream checks and retries, no history rewrites, no loop detection; a `post_tool` `end` on a successful `complete_task`; the result `Subagent 'generalist' finished. …` (SPEC-DIFF GC9) |
| args written back as the parsed object | `argument_text: model_order`; the wire reads the text back into the object |
| thoughts never sent back | the assistant entries keep `reasoning`; the wire drops it (`reasoning_replay: none` in effect) |
| stream checks, mid-stream retries, nudges | `post_response` handler `gemini_reply`: `retry` (with `replace_context` `messages` for the nudge and its ack, `wrap: false` text), `end` |
| the nudge is in the retried request only | the next turn's `pre_request` handler `gemini_turn` drops it with `replace_context` `messages` (gap 4) |
| local loop detection and recovery | `gemini_reply` (ported detector, `loop.ts`): `retry` with the interrupted-turn ack and the feedback as kept history; `end` on the second |
| LLM loop check at turn 30, 40, … | `gemini_turn` (the turn count, the history it sends); the request is the host's (gap 10) |
| masking, collapsing | the wire, run from `gemini_turn` at each turn's start (gap 3) |
| unknown tool, invalid arguments | `texts.unknown_tool` + the wire's suggestion (gap 6); `invalid_arguments: "{reasons}"`, reasons = ajv's message (recorded; gap 5) |
| errors as `response.error` | the default `tool_error` (canonical `{"error": …}`), read back by the wire, which knows which calls the host answered `ok` (gap 7) |
| results' order (update_topic first) | the wire sorts each turn's results as the scheduler does (gap 8) |
| generationConfig per turn | the wire, by settings profile (gap 2) |

## Gap table

| # | Where Fausth and Gemini CLI part | Where it stays | Covered? |
|---|---|---|---|
| 1 | **The wire is generateContent**, not Chat Completions: URL with the model, `contents`/`parts`, `functionDeclarations`, the SDK's member orders; consecutive same-role contents coalesced into one (the session context and the task share a content as two parts; a first-turn nudge is a third part) | wire (`mainBody`, `historyOf`) | covered |
| 2 | **Request parameters by turn:** the first turn keys on Harbor's alias, later turns on the resolved model (`chat-base` without our wrapper's alias) | wire (`PROFILES`; replay detects the profile) | covered |
| 3 | **Old tool outputs rewritten in the stored history** at each turn's start: masking (past 50k protected + 30k prunable estimated tokens; a saved file named `<tool>_<id>_<Math.random suffix>.txt` in `tool-outputs/session-<uuid>/`) and collapsing (history ≥ 256 KB: older results cut to 2,048 bytes, retrieval tools spared within 64 KB) | wire (ported), triggered by `gemini_turn`; the random suffix and the session folder come from the recording (replay) | covered (both provoked: s12, s16) |
| 4 | **A nudge in one request only** (and the `[Tool execution completed.]` model turn before it when the last content holds function responses) | `retry` adds it, the next turn's `pre_request` `replace_context` removes it | covered |
| 5 | **Validator messages:** ajv 8's first error (`params must have required property 'command'`) | `invalid_arguments: "{reasons}"`, reasons from the recording; live: `tools.ajvMessage` (approximate) | covered in replay |
| 6 | **Unknown-tool suggestion:** ` Did you mean one of: "a", "b", "c"?` by Levenshtein distance over the registered names | engine text + wire suffix (`toolSuggestion`) | covered |
| 7 | **Failed results are a member, not a text:** `response.error` vs `response.output` | the wire reads the canonical error text back; the host's `ok` set decides | covered |
| 8 | **Results not in call order:** the scheduler runs `update_topic` first and returns results in that order; the model turn keeps the calls' order | wire (same comparator, same sort) | covered |
| 9 | **A loop detected inside a reply with several calls:** the calls before the detected one were already handed to the scheduler and run with the recovery turn's | not modelled (the report says so) | **no** |
| 10 | **Side requests to Gemini model names** (LLM loop check; `google_web_search`, `web_fetch`): raw history and model ids no Fausth run can express | host: `gemini_turn` (texts, schedule and generation config in the file), the web tools' bindings | covered (s10, s14) |
| 11 | **web_fetch's skipped URLs** depend on DNS (private-IP check); its fallback (fetch the page directly, then a `web-fetch-fallback` summary request with the page) needs the network | replay reads the skipped URLs from the recorded result; the fallback summary request is **not** rebuilt (a recording with one says so) | partly |
| 12 | **Host values live:** the directory tree (`getFolderStructure`, ignore rules, 200 items), the locale date | replay: from the recording; live: a placeholder tree | replay only |
| 13 | **The LLM loop check confirming a loop** (confidence ≥ 0.9: double check, recovery) | unreachable through KIT (model not found); the runner stops with a note | no (unreachable) |
| 14 | **draft-07 `$schema`** in activate_skill's schema (last member) | file leaves it out, wire puts it back | covered |
| 15 | **Compression** (summary + verify requests, `[env + summary, ack, tail]`) | fires at ≥ 524,288 prompt tokens (half the 1,048,576 Gemini CLI assumes): beyond KIT's window, so never through the proxy | not modelled (unreachable) |
| 16 | **`@path` in the task** (file inclusion before the first request), `countTokens` for images/PDFs, images in tool results, background shells; **sub-agents** (`invoke_agent`): the `generalist` is rebuilt (`generalist.yaml`, a §13.1 launch from the runner; provoked: s19, recording run 1's cobol-modernization); other agents (codebase_investigator, cli_help, browser), a sub-agent's session memory part, its 20-turn limit and its final warning (recovery) turn, its 10-minute deadline, `complete_task` alongside other calls in one reply | not modelled (the generalist: covered); a recording with one shows NOT IDENTICAL there, the runner names it | partly |
| 17 | **Transport re-sends:** a request without response headers for 60 s is sent again unchanged | replay accepts an identical re-send after an unanswered entry | covered (not provoked) |

## Settings (what the run uses) and the static check's variants

| Profile | settings.json | generationConfig |
|---|---|---|
| `wrapper` (the run) | Harbor's + an alias for `kit.glm-5.3-flash` itself + `privacy.usageStatisticsEnabled: false` | HIGH on every request |
| `harbor-alias` | the same, telemetry on | HIGH on every request; bodies equal to `wrapper`'s |
| `harbor` | Harbor's unchanged | HIGH on the first request only, then `{"temperature":1,"topP":0.95,"topK":64,"thinkingConfig":{"includeThoughts":true}}` |
| `noeffort` | Harbor's without `reasoning_effort` | the `chat-base` config on every request |

**Correction to the research** (`request-assembly.md` §3, `README.md`): the research produced request 2 inside the
first turn (a hook in `processTurn`), so it showed HIGH there. In a real run every request after the first is a new
`processTurn` whose model config key is the resolved model, not Harbor's alias.

## Re-running the check

```bash
# the tarball: npm pack @google/gemini-cli@0.71.1 (sha256 3381cebd8a58b43ab161fd9302d5b1f097ab2eb010278176e8afd3533d1c98bc)
harnesses/gemini-cli/0.71.1/checks/static_check.sh <google-gemini-cli-0.71.1.tgz> <scratch dir>
```

About 50 s, 4 captures at once. Needs Node 22.23.1 at `~/.nvm/versions/node/v22.23.1` and gcc (netjail). One
recording: `node --import tsx harnesses/gemini-cli/0.71.1/run.ts replay <recording.jsonl> [--profile …]`.

Files: `checks/capture.py` (one scenario: Gemini CLI in netjail → `proxy/recorder.py` test instance →
`checks/kit_stub.py`), `checks/scenarios/` (19 scenarios + the three settings variants of s1),
`checks/build_yaml.py` (the harness file from the renders), `checks/build_generalist.py` (`generalist.yaml` from
`harness.yaml` and the sources; `--check <recording> <seq>` compares the tools with a recorded sub-agent request),
`checks/research_check.ts`. s19-subagent provokes the generalist in a git repository after the tree changed, with an
invalid `complete_task` answered before a valid one. The sub-agent's `generationConfig` is the first turn's of the
profile (its model `inherit` keys on the CLI's `--model`); only the `wrapper` profile's is checked (HIGH, as recorded).

## For the user

1. **Effort reaches only the first request with Harbor's settings.** Harbor's `reasoning_effort=high` writes an alias
   `runtime-kit.glm-5.3-flash-high`; Gemini CLI resolves it to `kit.glm-5.3-flash` and keys every later turn on that
   name, which falls back to `chat-base` (no `thinkingLevel`, temperature 1, topP 0.95, topK 64; through the proxy:
   no `reasoning_effort`, so KIT's default). Taken (decision 11, "high effort through the harness's own settings
   where Harbor's option doesn't reach the wire"): the wrapper adds an alias named `kit.glm-5.3-flash` with the
   same config, so every request carries HIGH and nothing else changes. Options: (a) this, **recommended**; (b) as
   Harbor ships it (HIGH once, then KIT's default effort); (c) an override that adds HIGH to `chat-base`'s sampling
   (temperature/topP/topK sent too).
2. **Telemetry off** (decision 11): no body byte changes; the model requests lose the `x-gemini-api-privileged-
   user-id` header (a random per-install UUID) and Clearcut's lookups of `play.googleapis.com` stop. Taken.
3. **Pinned Node 22.23.1** (decision 11, "everything pinned"): Harbor installs nvm's latest 22.x, which puts its
   version into two skill paths of the system prompt. The wrapper pins 22.23.1 (the static check's) and installs the
   package from `npm pack` only if its sha256 matches. Alternative: Harbor's `nvm install 22` (recorded per trial).
4. Side calls naming Gemini models stay as shipped and fail at KIT (decision 11): checked offline, the loop check
   from turn 30 and the web tools' requests get KIT's 400 and change nothing else; web_fetch's direct-fetch fallback
   still fetches pages from the container (outside the proxy) and then asks a Gemini model, which fails too (gap 11).

## Live mode

`run.ts live` is written, never run (it would call a model): Fausth's engine with the same handlers, the wire against
`--base-url`, stub tools (`tools.ts`; `--no-tools` answers every call with a fixed text). Its host values are
approximations (gap 12). It doesn't launch the generalist: `invoke_agent` gets the stub tools' "not implemented".

## On the runner library (2026-12-03)

The user's decisions 20 and 21 (`lib/README.md`). `run.ts` takes its flags, harness loading (`loader.ts` is gone),
recording lines, the per-request comparison (`Tally`) and the verdict lines from `lib/ts/src/`. 0.7.3 form in the files
(`checks/build_yaml.py`, and `generalist.yaml` built from it): activate_skill's schema keeps draft-07's `$schema` as its
last member, as Gemini CLI sends it (GC8): the wire no longer puts it back. GC4's `{host}` suggestion and GC5's `ok`
member were already in the 0.7.3 pilot. A main request Gemini CLI sent again after no answer is an `attempt` entry with
the next response. Not taken up: GC1's results in log order (the wire's scheduler sort stays), GC2's `rewrite` and GC3's
`transient` (the wire's masking and the next turn's `replace_context` stay). Runner 1,377 → 1,312 lines (`run.ts`,
`wire.ts`, `loop.ts`, `tools.ts`; `loader.ts` removed); harness.yaml and generalist.yaml unchanged in length. verify: 11
of 11; static check ALL OK.

## On the runner library, phase 2, and Fausth 0.7.4's forms (2026-12-07)

The command line (`cli.main`, `cli.task`), the hosts' task and values (`host.baseHost`; a sub-agent's host has no
user), the reply's calls by tool and normalised arguments (`replay.Calls`), how the copy's run ended
(`replay.runRecorded`), the verdicts and the log (`replay.finish`), and live's posts (main and side requests,
`live.post`, one try each as before) and end (`live.finish`) now come from `lib/ts`. No 0.7.4 form moved into the
file. The loop detection stays code, as the 0.7.4 port already said: its repeated-call check (five identical calls in a
row) shares `gemini_reply` with GeminiChat's stream checks and retries, and its content check hashes 50-character
chunks of the streamed text, which no streak reads; the LLM loop check at turn 30, 40, … and the tool-output masking
are side requests and history rewrites of `gemini_turn`, whose turn count includes Gemini CLI's own retries. Runner
1,312 → 1,282 lines; harness.yaml 425 → 425. verify 11 of 11. Static check not run (Gemini CLI's package is no longer
on this machine).
