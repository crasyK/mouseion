# pi 1.2.0 vs 1.5.2 vs 1.6.0: the model-facing layer

Research for Mouseion's first copy (the pi harness). Done 2026-11-24 from source; nothing was installed or run.
Scope: headless `pi --print --mode json` with a custom OpenAI Chat Completions provider, as the Harness Leaderboard
and Harbor run it. Only what changes the bytes sent to the model counts; TUI and integrations are out of scope.

## Sources

**Canonical repo:** https://github.com/earendil-works/pi (monorepo; `badlogic/pi-mono` resolves to the same HEAD
commit). **Packages** (npm scope `@earendil-works`, renamed from `@mariozechner`, whose last release is 0.73.1 of
2026-05-07; Harbor treats 0.74.0 as the rename): `pi-coding-agent` (the `pi` CLI), `pi-ai` (provider layer),
`pi-agent-core` (agent loop), `pi-schema` (tool-argument validation, from 1.5.0), plus `pi-tui`, `pi-mcp`,
`pi-codemode`, `pi-telemetry`. Latest release on 2026-11-24: **1.6.0** (2026-11-20; npm `latest`).

**License:** MIT, "Copyright (c) 2025 Mario Zechner" (repo `LICENSE`, unchanged across the three tags; npm `license: MIT`).
Copying or quoting requires keeping the notice.

| Version | Git tag (commit) | npm tarball `@earendil-works/pi-coding-agent` (sha256) | npm date |
|---|---|---|---|
| 1.2.0 | `v1.2.0` `06a466935536f8c9bcacb2d5efc0fc021be1bdff` | `1dfed308f46a69aec06bf9dc20700ddc6fe2370b1898f01334b7898397541e66` (integrity `sha512-h/4WaVWv…GNEQ==`, matches the leaderboard lock) | 2026-10-12 |
| 1.5.2 | `v1.5.2` `b4afdddf44e059c67ccf5097e5317d913521b470` | `691bde186273b457d9d1c41d0fd47b57853b5e85ded1add1a1f6b78e66c261f4` | 2026-11-10 |
| 1.6.0 | `v1.6.0` `faac585884ae2c013a6b1400f3e9e77f10b34bac` | `85d5de404e019e850c90ee9ac6dc6c16240da122fdce0314895608164030336b` | 2026-11-20 |

Downloads (untrusted, read only) were in the session scratchpad: shallow clones of the three tags and `npm pack`
tarballs of `pi-coding-agent`, `pi-ai`, `pi-agent-core` at each version (plus `pi-ai`/`pi-agent-core` 1.5.0, which the
leaderboard lock resolves). Source paths below are relative to the repo root.

**The `pi` binary is self-contained.** Its `bin` is `dist/bundle/cli.js`, an esbuild bundle that includes pi-ai and
pi-agent-core (no bare import of any `@earendil-works/*` package in the 1.2.0, 1.5.2 or 1.6.0 bundle; the bundled
provider code matches each tag). So the leaderboard's note that its 1.2.0 trials ran pi-ai 1.3.0/1.4.0 (and its lock's
pi-ai 1.5.0) does not change what the CLI sends: **leaderboard pi = 1.2.0 code throughout.**

## Files

| File | What | Built from |
|---|---|---|
| `system-prompt-1.2.0.txt`, `-1.5.2.txt`, `-1.6.0.txt` | the rendered default system prompt (default tools, no AGENTS.md, no skills); `${PKG}` = pi's install dir, `${CWD}` = working dir | `packages/coding-agent/src/core/system-prompt.ts`, tool files' `promptSnippet`/`promptGuidelines` |
| `system-prompt.diff` | unified diffs 1.2.0→1.5.2 and 1.5.2→1.6.0 (identical) | |
| `prompt-assembly.md` | section order, AGENTS.md/CLAUDE.md loading, skills block, what is absent (no date, no OS) | `system-prompt.ts`, `resource-loader.ts`, `skills.ts`, `cli/initial-message.ts`, `packages/ai/src/utils/text.ts` |
| `tools-<v>.json` | the `tools` array exactly as sent (read, bash, edit, write) | `core/tools/{read,bash,edit,write}.ts`; TypeBox 1.3.27 emission order (`type`, `required`, `properties`, then options) checked in the bundle |
| `tools-optional-<v>.json` | grep, find, ls (registered but not active by default) | `core/tools/{grep,find,ls}.ts` |
| `tools.diff` | default tools identical in all three; grep `glob` and find `pattern` descriptions change | |
| `request-assembly.md` | compat flags for a custom host, body keys and order, `max_completion_tokens`, thinking mapping, reasoning replay, message conversion, images, headers, retries, caching | `packages/ai/src/api/openai-completions.ts`, `simple-options.ts`, `transform-messages.ts`, `models.ts`, `utils/estimate.ts`, `utils/identity.ts` |
| `example-request-1.5.2.json` | a first request and second-turn messages in pi's key order (placeholders in `<…>`) | |
| `tool-results.md` | truncation limits and every model-facing string of bash, read, edit, write; error and validation texts | `core/tools/*`, `packages/agent/src/agent-loop.ts`, `packages/ai/src/utils/{validation,json-parse}.ts` |
| `compaction.md` | trigger, cut point, replacement, the summary request and its prompts verbatim | `core/compaction/*`, `core/agent-session.ts`, `core/session-manager.ts`, `core/messages.ts` |
| `changelog-excerpts.md` | changelog entries 1.3.0–1.6.0 that touch this layer, with their effect | `packages/{coding-agent,ai,agent}/CHANGELOG.md` at `v1.6.0` |

Every literal string in the system prompts and tool files was checked against the shipped npm bundle of its version
(0 missing). The `system-prompt-*.txt` files end with one newline that is not part of the prompt; the JSON files
are pretty-printed (pi sends compact JSON with the same key order). The leaderboard config files read: `hlb/harbor_ext/agents.py` (class `HFPi`), `hlb/data/harnesses.json`,
`hlb/data/locks/pi/*` of the Space `joelniklaus/harness-leaderboard`; Harbor's adapter
`src/harbor/agents/installed/pi.py` (main branch of `laude-institute/harbor`).

## What differs (custom openai-completions provider, print/json mode)

| Part | 1.2.0 → 1.5.2 | 1.5.2 → 1.6.0 | Size for a copy |
|---|---|---|---|
| 1. System prompt | preamble, tools tail, edit rules (4→2 bullets), docs section; skills path sentence | **none** | data only (strings) |
| 2. Tools (default read, bash, edit, write) | **none** (schemas and descriptions identical) | **none** | none; grep/find descriptions differ but are inactive |
| 3. Tool results | whitespace-only output → `(no tool output)`; bash timeout adds a background-process sentence; malformed argument JSON now an error with raw text (1.2.0 ran with partial args); validation messages from pi-schema instead of TypeBox (`missing` vs `must have required properties …`); read/edit internals rewritten with the same output | read on text-only models drops the "[Current model does not support images…]" note; bash shows the end of a single over-long line instead of nothing | small, except the validator message catalogue (moderate, only on invalid calls) |
| 4. Message assembly | `max_completion_tokens` formula (same value unless `maxTokens` > 32768); `tools: []` with no tools but tool history (1.2.0 only); `User-Agent` format | system role default for non-OpenAI hosts (`developer`→`system` with reasoning on; none if `supportsDeveloperRole:false` is set, as the leaderboard does); OpenAI SDK 7.19→7.59 (headers) | small |
| 5. Context policy | summary `max_completion_tokens` (13107/8192 caps → model maxTokens); split-turn custom instructions; recovery fix | none | small |
| 6. Other bytes | none found by default (no date, no cache hints, built-in extension tools inactive, cache warming inert for custom models) | none | none |

Same in all three: section structure, default tool set and order, `store:false`, `stream_options`, no temperature or
`tool_choice`, `reasoning_effort` mapping, earlier reasoning sent back in the field it arrived in
(`reasoning_content`/`reasoning`), tool-call arguments re-serialised from the parsed object, bash tail and read head
truncation at 2000 lines / 50 KB, compaction at `contextWindow − 16384` keeping ~20000 tokens, the summary prompts.

## Recommendation

Copy **1.5.2 first**, as a pack with a version switch.

- **(a) HF adapter:** Hugging Face's pi LoRA was trained on pi 1.5.2 ("In our final docker images, we use Pi `1.5.2`",
  blog harness-adapters-at-scale; evaluation used thinking off and temperature 0.8). A 1.5.2 copy is the only one whose
  bytes match what the adapter learned.
- **(b) Staying current:** 1.6.0's model-facing layer equals 1.5.2's for this setup: same prompt, same tools, same
  compaction, same validator (`packages/schema` unchanged). The differences are the default system role (moot with
  `supportsDeveloperRole` set explicitly), one note in image reads, one bash edge case, and headers. A 1.6.0 variant is a
  few flags on the 1.5.2 copy; recording both costs little.
- **(c) Work:** 1.2.0 adds the older prompt strings (trivial), the whitespace rule and `tools: []` branch (trivial),
  summary caps and the old `max_completion_tokens` formula (small), and TypeBox's error messages and partial-JSON
  behaviour for bad tool calls (the only part that needs real care). Since the leaderboard is now inspiration only
  (the user, 2026-11-24), 1.2.0 can wait; it stays reachable as a variant of the same pack.

For record/replay: Nemotron on vLLM will see the system prompt as `system` in 1.6.0 by default but as `developer` in
1.2.0/1.5.2 unless `compat.supportsDeveloperRole: false` is set; set it explicitly in every recording so the versions
stay comparable.

## Could not determine (from source alone)

- Exact bytes on edge paths not checked against a recording: streamed `read` versus whole-file `read` on odd ranges,
  edit fuzzy matching, image resizing output, the full TypeBox/pi-schema error message catalogue.
- HTTP headers in full: the OpenAI SDK's `X-Stainless-*` set and values were not traced line by line.
- How Hugging Face configured pi for training: provider, `models.json` (context window, `maxTokens`, compat flags),
  how temperature 0.8 and "thinking off" reached the server (pi sends no temperature by default; `samplingParams` in
  `models.json` or the server's defaults could), and whether their 1.5.2 had any patches. The blog does not say.
- Which leaderboard Harbor version passed the task as an argument (`-- <task>`, as documented) rather than on stdin
  (current Harbor); both give the same user text, but not verified.
- Model-switch, steering and follow-up paths, MCP/skills/extension setups, and `/reload` mid-run (not used by the
  leaderboard's print runs).
