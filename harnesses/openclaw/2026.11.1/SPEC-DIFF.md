# OpenClaw 2026.11.1: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-2 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi Code K1–K5.

Nothing here is decided. "Recurs" names the other entries with the same need.

## C1. Context as a user message of its own, unwrapped (gap 2)

- **OpenClaw:** the runtime-context message ("OpenClaw runtime context:" … "End OpenClaw runtime context.") is a user
  message of its own after the task, and again after every new attempt's instruction (role `developer` on a model
  entry with `compat.supportsDeveloperRole`).
- **Fausth 0.7:** `pre_request` `add_context` is a wrapped user-role message that merges with the task (§9.3).
- **Stand-in:** hook `openclaw-runtime-context` (`pre_request`, `add_context`); `wire.ts` splits the `openclaw-*`
  wrapper out of the merged message, unwrapped.
- **Proposal:** Kimi K2's: `wrap: false` on `add_context`, a message of its own, never merged (retry's rule).
- **Recurs:** Kimi K2, OpenCode O4; now three harnesses.

## C2. Host values in hook texts (gap 3)

- **OpenClaw:** the task's stamp `[Thu 2026-11-26 19:09 UTC] `, the Runtime line (host, cwd, OS, kernel, arch, Node,
  model, shell), the runtime context's date, zone and exec sessions, each new attempt's stamp.
- **Fausth 0.7:** §2.1 fills `prompt` and tool descriptions only; `with` is taken as written.
- **Stand-in:** the bindings fill `{placeholders}` in `with` (`run.ts`); replay reads the values from the recording.
- **Proposal:** Kimi K3's (fill §2.1's placeholders in built-ins' `with.text`); for OpenClaw the texts sit in
  `user_prompt` `replace` and `retry` texts made by bindings, so a second part would be needed: §2.1's `${NAME}` in a
  hook decision's `text` as the engine renders it, with time-of-event values (`${STAMP}`?). Not recommended yet: the
  minute changes during a run, which no load-time value captures.
- **Recurs:** Kimi K3 (the date), mini-swe-agent M4 (handled by `replace`).

## C3. A failed reply kept as a fixed text (gap 10)

- **OpenClaw:** a reply that failed after it streamed text (no `finish_reason`, a malformed call) stays in the
  conversation as `[This turn failed before it completed. Do not redo its work without confirming with the user
  first.]`, before the next attempt's instruction; without text it is dropped.
- **Fausth 0.7:** `retry` keeps the reply as it is (`keep_reply: true`) or drops it.
- **Stand-in:** the host's model response gives such a reply the marker as its `text`; the binding keeps it. The log
  then shows the marker, not the partial text.
- **Proposal:** `keep_reply` may be a string: the reply stays as an assistant message with that text and no calls
  (`keep_reply: "[This turn failed …]"`). Small, and the log keeps the model's own text.
- **Recurs:** none rebuilt yet (OpenCode drops a broken reply; Kimi retries unchanged).

## C4. Requests to the model endpoint that aren't model calls (gap 12)

- **OpenClaw:** the memory index sends `POST <baseUrl>/embeddings` (`text-embedding-3-small`, the memory files'
  chunks) with the provider's key, at session start, three attempts against KIT's 500.
- **Fausth 0.7:** no concept; side requests are a host's business.
- **Stand-in:** a `session_start` hook whose binding sends them (live) or compares them (replay) and returns `allow`.
- **Proposal:** none for the spec (environment). Mouseion's replay convention: side requests at the model endpoint
  are compared as their own ordered stream, not by their position among model requests (they race).
- **Recurs:** Hermes's server-type probes (`/api/tags`, `/props`, …) are the same kind (D-series "wire details").

## C5. The settled-turn finalization: a request in another projection (gap 11)

- **OpenClaw:** after settled tools and a reply without visible text, an isolated request without system prompt and
  tools: the raw task, the runtime context unquoted, the calls and results, the instruction (asked up to twice); its
  text ends the run.
- **Fausth 0.7:** a `retry` asks again within the same projection (system prompt and tools always rendered); §13.1's
  binding can launch another run, whose task is one user message, not this conversation.
- **Stand-in:** the `post_response` binding builds the request from the host's last request and ends the run.
- **Proposal:** none recommended: it is one harness's own projection. If it recurs, OpenCode O6 (system and tools in
  the hook input) plus a `retry` member `tools: false` would cover the tool-less part, not the raw-task rewrite.
- **Recurs:** none rebuilt (pi's and OpenCode's text-only summary requests are compactions).

## C6. Conditional text without blank lines around it (gap 4)

- **OpenClaw:** a brand-new workspace (an empty task directory) gets three texts an existing one (a task directory
  with `.git`) doesn't: the "Reminder: commit your changes …" and "## Bootstrap Pending" lines after `Working
  directory:`, the injected BOOTSTRAP.md (5.7 KB), and `- **Name:**` in IDENTITY.md (`- Name: main` otherwise).
  OpenClaw's sections are separated by single newlines.
- **Fausth 0.7:** §2.1's `${if NAME}` … `${end}` block is a paragraph: it needs `\n\n` before and after, which the
  text doesn't have; a slot (`\n\n${NAME}`) likewise.
- **Stand-in:** three declared host values (`BOOTSTRAP_NOTES`, `BOOTSTRAP_FILE`, `IDENTITY_NAME`) whose values are
  OpenClaw's texts or `""` (the texts in `checks/renders/`; replay reads them from the recorded prompt). The file then
  no longer holds those texts.
- **Proposal:** a line form of the block: `${if NAME}` and `${end}` each on a line of its own (`\n${if NAME}\n` …
  `\n${end}\n`), the lines removed with the block when the value is `""` and only the marker lines when it isn't.
  Keeps every text in the file; the value is then a flag (`"1"` / `""`).
- **Recurs:** Hermes D6's vanishing paragraphs used the paragraph form; OpenClaw is the first with line-separated
  conditional sections.
- **Since 0.7.2 (2026-11-30, run 1):** a second condition of the same shape: inside a git repository OpenClaw adds a
  `## Conversation Context` section with the repository's project key (nine of run 1's ten images have no git, so
  none). A third line block `${if PROJECT_KEY}` whose body also writes `${PROJECT_KEY}`: the value is the flag and the
  text at once. 0.7.2's line form covers it; nothing new to propose. (`repo=<root>` in the Runtime line, a hook text
  filled by the binding, is dropped host-side like `shell=`.)

## Joins round 1 rows (no new proposal)

- **Tool-name aliases** (gap 8): `bash` → `exec`, `apply-patch` → `apply_patch`, case and structured names; `post_response`
  `modify` covers it in 0.7. Now three harnesses (Hermes D3, OpenCode O1, OpenClaw).
- **Repair arguments before the schema check** (gap 7): OpenClaw's coercion, covered by 0.7's `pre_check` `modify`
  with `shown: model`.
- **Call ids rewritten by the harness** (gap 5): letters and digits only, ≤ 40, unique, every request; host.
- **A decision that ends the run** (gap 13): a malformed call → `end` (0.7 has it on `post_response`).
- **Compaction shapes** (gap 14): not built here; pi's summary request plus OpenClaw's safeguard and merge requests
  would join the review-2 compaction row once a recording shows them.
