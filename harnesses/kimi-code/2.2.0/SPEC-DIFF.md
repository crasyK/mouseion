# Kimi Code 2.2.0: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-2 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5.

Nothing here is decided. "Recurs" names the other entries (and researched harnesses) with the same need.

## K1. Tool schemas that name another JSON Schema dialect (gap 2)

- **Kimi:** every tool's `parameters` starts with `"$schema": "http://json-schema.org/draft-07/schema#"` (zod's
  JSON Schema output). The model sees that member in every request (26 times, ~1.2 KB).
- **Fausth 0.7:** `input` is JSON Schema 2020-12; the file schema allows `$schema` only with the 2020-12 URI, so the
  file is invalid as sent (§3.2, `schema/harness.v0.7.json` `$defs.schema`).
- **Stand-in:** `checks/build_yaml.py` leaves the member out of each `input` (after checking it is first and is
  draft-07); `wire.ts` puts it back first. Every keyword Kimi's schemas use (`type`, `properties`, `required`,
  `additionalProperties`, `enum`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`, `maximum`,
  `exclusiveMinimum`, `exclusiveMaximum`, `anyOf`, `propertyNames`, `default`, `description`) means the same in both.
- **Proposal:** (a) allow `$schema` with the draft-07 URI as well, validated with draft-07's rules (engines' validators
  all have it); or (b) treat a `$schema` member as text the model sees and validate every schema as 2020-12, a
  harness author being responsible for keywords that differ (`items` arrays, `dependencies`, `definitions`). (b) is
  smaller; (a) is exact.
- **Recurs:** any harness whose schemas come from zod-to-json-schema or Pydantic v1 (draft-07 output) and keep the
  member; Kimi is the first rebuilt one.

## K2. Context added as a user message of its own, unwrapped (gap 3)

- **Kimi:** after the user's task, the date and permission reminders are separate user messages
  (`<system-reminder>\n…\n</system-reminder>`), never merged with the task or with each other; the subagent gets a
  third; a date change during the run adds one more between steps.
- **Fausth 0.7:** `add_context` on `user_prompt` is appended to the user's text with `"\n\n"` and the wrapper (§9.3);
  on `pre_request` it is a wrapped user-role message that merges with neighbouring contributions. Only a `retry`'s
  unwrapped text is a message of its own.
- **Stand-in:** hooks `kimi-date`, `kimi-permission`, `kimi-subagent`, `kimi-date-change` return `add_context` with
  Kimi's text; `wire.ts` splits each `kimi-*` hook wrapper out of the merged user message into its own message,
  unwrapped (§9.2's escape undone).
- **Proposal:** `wrap: false` on `add_context` (OpenCode O4's member), with retry's rule: an unwrapped contribution
  is a user message of its own, never merged, logged whole. Kimi's reminders become plain hooks (K3 for the date).
- **Recurs:** OpenCode O4 (`<system-update>` text without the wrapper); researched (`research/*-versions/README.md`):
  ZCode (five or six separate user messages before the task), Crush (a todo reminder, then the task as its own user
  message), fx; Claude Code puts its reminders in separate content blocks of one user message (a neighbouring need).
  **Strong candidate.**

## K3. Host values in hook texts (gap 4)

- **Kimi:** the date reminder's text holds the ISO date (`Today's date is 2026-11-26. …`).
- **Fausth 0.7:** placeholders are filled in `prompt` and tool descriptions only; `with` is taken as written (§2.1).
- **Stand-in:** the reminder's `with.text` holds `{date}`; the binding `kimi_reminder` fills the host's DATE.
- **Proposal:** fill §2.1's placeholders also in the `text` of a built-in's `with` (`core_context`, `core_deny`):
  then Kimi's date reminder is `run: core_context, with: {text: "<system-reminder>\nToday's date is ${DATE}. …"}`,
  with no host code. (Filling all of `with` would also reach sub-agent harnesses handed in `with`, which §13.1 fills
  at launch with the launching host's values; limiting it to built-ins' `text` avoids that.)
- **Recurs:** harnesses with date or environment reminders as messages (ZCode researched: the date in one of its
  opening user messages).

## K4. Compaction that leaves several messages (gap 6)

- **Kimi:** after a compaction the context is the user's own messages (verbatim, within a token budget, head + tail
  with an elision note otherwise), the summary message, a continuation reminder, and the date and permission
  reminders again: five messages for a one-task run. The summary request is the main conversation plus an instruction
  message, with `max_tokens` set; a cut-off or empty summary drops the oldest message and asks again.
- **Fausth 0.7:** `replace_context` leaves one user message (plus the newest `keep` messages, unchanged, after it),
  §5.4/§9.3; the hook input has no system prompt or tools (OpenCode O6).
- **Stand-in:** `compaction.ts` returns `replace_context` with `wrap: false` whose text is the five messages as
  `kimi-*` wrappers; `wire.ts` splits them (as K2). The summary request takes the system prompt and tools from the
  host's last request and sets its own `max_tokens`.
- **Proposal:** the round-1 row's `replace_context` with a `messages` list: `[{text, wrap?} | {keep: <index>}]`, each
  item a user message of its own (unwrapped ones never merged), `keep` items naming messages of the hook input's
  `context` to carry over unchanged in place (Kimi keeps the user's messages *before* the summary, which `keep`'s
  "newest n after the text" can't say). Plus OpenCode O6 (`system`, `tools` in the `pre_request` input).
- **Recurs:** pi gap 7, Hermes D4, OpenCode (in-thread summary), Qwen Code (research); **the fifth shape**. Review 2's
  item by the user's decision 10.

## K5. A model-facing tool bound to a sub-agent the file names (gap 8)

- **Kimi:** `Agent` (and `AgentSwarm`) start a subagent from a fixed profile the model picks by name
  (`subagent_type`, default `coder`); the profile's prompt and tools are Kimi's, not the model's.
- **Fausth 0.7:** a binding that launches another run (§13.1) is handed its harness in a hook's `with` (a handler) or
  in the call's arguments (a tool, by convention `harness`). Kimi's model passes a prompt, not a harness; `core_spawn`
  (§10) takes the harness from the model too.
- **Stand-in:** the runner binds `Agent` to a run of `subagent-coder.yaml` (the deployment's choice); `harness_hash`
  doesn't cover the subagent's harness.
- **Proposal:** a `with` member on a `tools` entry (static arguments for its binding, as hooks have), so the file
  names its sub-agents and the caller's hash covers them: `Agent: {description, input, with: {profiles: {coder:
  {$include: subagent-coder.yaml}}}}`; the binding picks the profile from the call's arguments. Alternatively a
  handler-style indirection: the tool's binding calls a declared handler whose hook-less `with` carries the harness.
- **Recurs:** OpenCode's `subagent` tool (named agents, not rebuilt: its gap 12), Hermes's title (a handler, covered by
  §13.1). Parallel launches (`AgentSwarm`, background agents) are a separate need: requests that interleave.

## Not a spec change

- **Argument text** (gap 7): `model_order`. The research's "verbatim" claim, which `as_sent` cited alongside
  mini-swe-agent, didn't hold once Kimi's whole loop ran (NOTES.md, "Research corrections").
- **The executor's call order** (gap 5): `post_response` `modify` (0.7) expresses it.
- **Wall time in results** (gap 10): the tool's output; the tool pack produces it.
- **The reasoning field per part, the content array, the projector's clean-ups, empty-reply retries** (gap 9): wire.
