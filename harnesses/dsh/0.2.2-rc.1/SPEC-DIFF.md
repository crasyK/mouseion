# DeepSeek Harness (dsh) 0.2.2-rc.1: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-3 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi K1–K5, Qwen Q1–Q8, Codex X1–X6, OpenClaw C1–C6, Grok
G1–G10, fx F1–F6.

Nothing here is decided. "Recurs" names the other entries with the same need.

## DS1. Context as user messages of their own, unwrapped (gap 3)

- **dsh:** after the task, the instruction reminder (`<system-reminder>` with AGENTS.md/CLAUDE.md) and the
  runtime-context snapshot are separate user messages; between steps each repeat-tool reminder, job notice and
  working-directory note is one too. Never merged, never wrapped.
- **Fausth 0.7:** `add_context` is wrapped and merges with neighbouring user-role contributions (§9.3).
- **Stand-in:** `user_prompt` and `pre_request` hooks return `add_context`; `wire.ts` splits each `dsh-*` wrapper out of
  the merged message, unwrapped.
- **Proposal:** Kimi K2's `wrap: false` on `add_context` (a message of its own, as retry's unwrapped text).
- **Recurs:** Kimi K2, OpenClaw C1, OpenCode O4, Grok G1, fx F1, Codex X1: the seventh harness.

## DS2. Context sent again only when its text changed (gap 3, 7)

- **dsh:** the runtime-context snapshot (`Current runtime context. This snapshot supersedes …`) is re-rendered before
  every request and sent as a new user message only when its text differs from the last one the conversation still
  holds: after the `working_directory` tool, or after a compaction removed the old one.
- **Fausth 0.7:** a hook can add context every request; whether the text changed is the handler's own state.
- **Stand-in:** the binding keeps the last snapshot; replay reads new ones from the recording; after a compaction the
  `retry` decision's unwrapped `text` carries it.
- **Proposal:** an `add_context` member `once_per_text: true` (rendered only when no earlier, still-rendered
  contribution of the same hook has the same text); with DS1 this makes dsh's snapshot a plain `core_context`-like hook.
  Small, and only dsh needs it so far: **custom** unless another harness shows it.

## DS3. Compaction that rewrites kept messages (gap 7)

- **dsh:** on a context overflow, every tool result over 8,192 code points is pruned **in place** (first 4,096 +
  `\n\n[... tool result middle pruned ...]\n\n` + last 1,024), the kept ones included, so every later request shows
  the pruned text; then the span before the newest message (kept with its tool pair) is summarised and replaced by one
  framed user message; the snapshot comes again after the kept messages when it was in the span.
- **Fausth 0.7:** `replace_context` keeps its newest `keep` messages "as they were"; nothing can change a kept tool
  message's text.
- **Stand-in:** `retry` with `replace_context` (`keep`, `wrap: false`; kept user contributions of a merged message are
  carried as `dsh-*` wrappers in the replacing text); the wire remembers the pruned texts by call id and sends those.
- **Proposal:** a `replace_context` member `rewrite: [{call_id, text}]` (tool messages whose text is replaced from then
  on, logged in the hook entry), or Grok G7's declared `prune` policy applied by renderers if the threshold and cut are
  enough. With K4/Q4/X6's `messages` list, dsh's whole compaction becomes one decision.
- **Recurs:** Grok G7 (request-time pruning, but not persistent), OpenCode's pruning (research), the compaction-shape
  row (now eight shapes).

## DS4. Host values in hook texts (gap 2)

- **dsh:** the snapshot's working directory (JSON-quoted).
- **Stand-in:** the binding fills `{cwd}` in `with.text`.
- **Proposal:** Qwen Q8's (fill §2.1's `${NAME}` in hook `with` strings); then `${CWD}` written as
  `Current working directory: "${CWD}".` needs a JSON-quoting form: a standard name `CWD_JSON`, or §2.1 filling only
  and dsh's quoting left to the host (paths with `"` or `\` are rare).
- **Recurs:** Kimi K3, Qwen Q8, Codex X2, OpenClaw C2, Grok G2, fx F2: the seventh harness.

## DS5. A launched run's own request parameters (gap 5)

- **dsh:** the title request uses the model's first declared effort (`low`) and `max_completion_tokens` 4,096 while the
  main run uses `high` and 128,000; it is skipped when the framed input is over 4,096 bytes.
- **Fausth 0.7:** §13.1 lets the host give a launched run's requests parameters of their own; skipping is the
  binding's (answer `allow` without launching).
- **Proposal:** none needed. (A file-level way to say "this binding's requests use effort X" would make the title
  harness self-describing; Hermes's title has the same need. Optional.)

## DS6. Attempts that never reach the engine (gap 6)

- **dsh:** up to 5 re-sends per step of the identical request (empty reply, 429, 5xx, timeout, broken stream), with
  durable `llm/retry` events in dsh's own log.
- **Stand-in:** the host re-sends inside `model()`; the Fausth log shows only the answer that counted.
- **Proposal:** Grok G10's `attempt` log entry (outside view and rendering).
- **Recurs:** Grok G10, Kimi (retries), Codex, Hermes.

## DS7. A reply limit computed from the request (gap 13)

- **dsh:** `max_completion_tokens` = pi-ai's clamp of 128,000 against `ceil(chars/3.5)` of the whole context (inert
  below ~750,000 tokens with dsh's 1,000,000 window).
- **Proposal:** none (provider extra in the host). Same code as pi 1.5.2's wire with a different input.

## DS8. Hook texts the engine shortens (gap 14)

- **dsh:** an AGENTS.md of up to 65,536 bytes, and job notices with up to 2 KiB of output, are context the model reads
  in full.
- **Fausth 0.7:** a wrapped decision's `text` is excerpted to `limits.max_hook_text` (default 4,000 code points) before
  it is logged and rendered (§5.4); only unwrapped texts are exempt. A rebuild that forgets the limit silently changes
  the model's tokens.
- **Stand-in:** `limits: {max_hook_text: 1000000}`.
- **Proposal:** exempt `add_context` texts from the excerpt (they are content, like the unwrapped texts already
  exempted), keeping it for `deny`/`continue` texts, which are a rule's message; or raise the default. A spec change
  either way, small.
- **Recurs:** any harness with instruction files as hook context (Codex X1's AGENTS.md, OpenClaw's bootstrap files,
  Grok's rules): their entries should check their limits.

## DS9. Subagent tools (gap 12)

- **dsh:** `subagent` (fresh context), `subagent_fork` (a copy of the parent's history), `workflow` (a JavaScript
  script fanning out subagents), with results arriving later in the conversation ("the next result starts a new turn").
- **Proposal:** Kimi K5's `with` on tools naming the sub-agent harness; a fork needs a launched run that starts from the
  parent's history (Qwen Q3). Not built here.
- **Recurs:** Kimi K5, fx (gap 11), Qwen Q3.
