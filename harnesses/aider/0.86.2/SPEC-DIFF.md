# Aider 0.86.2: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-4 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is
decided.

Aider is the first harness without tools, and the first whose every request is rendered from scratch. 0.7.2 carries
both (a `stop` hook with `continue` `wrap: false`; `replace_context` with `messages` and `system`), so the items below
are about how heavy that is and about what stays host code.

## A1. A request rendered from the harness's own state, every time (gap 2)

- **Aider:** `format_chat_chunks` builds each request anew: system message, a scripted example conversation, the repo
  map with a canned reply, the history (with Aider's own "I committed … / Ok." pairs), the files with a canned reply,
  the current turn with the reminder appended to its last user message. Nothing is appended to a transcript.
- **Fausth 0.7.2:** a `pre_request` hook answers `replace_context` with `system` and a full `messages` list on every
  request (kept messages by index, new user and assistant texts). It works, byte for byte, in 15 scenarios.
- **Cost:** every request logs the whole list again (the `hook` entry holds all new texts, the example and the files
  included), and the binding must match its rendering against the engine's context to keep the model's own messages
  by index.
- **Proposal (small):** none needed for correctness. If the log size matters: a `replace_context` member
  `transient: true` meaning "this request only; the next request starts from the conversation before it" (then the
  log keeps the transcript of the model's own messages, and the hook's list is a view). Qwen Q1's `volatile` items
  are the same idea for single messages.

## A2. A side request triggered by the host's action (gap 7)

- **Aider:** after an applied edit it asks the model for a commit message (the turn flattened to `USER: …` text plus
  the diff); after the turn moves into the history it may summarise the history in a thread. Neither follows a model
  event: the trigger is the host's write and commit.
- **Fausth 0.7.2:** the `stop` hook's binding launches `commit.yaml` / `summary.yaml` through §13.1's
  `harness_binding`, so the requests come from harness files; the decision to launch and the task text are host code.
- **Proposal:** none; §13.1 bindings callable from any hook's handler cover it. Recorded because Hermes (title) and
  Gemini CLI (loop check) also launch side requests from handlers.

## A3. Machine output inside messages, not as `${NAME}` (gaps 3, 5)

- **Aider:** the repo map, file contents, lint reports, diffs, commit hashes and scraped pages are rendered into
  messages Aider writes itself. They are run-time values with no fixed slot in a text.
- **Fausth 0.7.2:** the bindings put them into the `messages` and `continue` texts; `${NAME}` is used only for the
  fence and the language line.
- **Proposal:** none. A replay of such a harness needs these values from the recording; `docs/design.md` already says
  host values come from the recording (§14).

## A4. A background request whose result is applied by timing (gap 6)

- **Aider:** the summarizer thread copies the history either before or after the commit note is appended; the summary
  replaces the history at the next request only in the second case. Which one happens is a race.
  When the summary is the run's last act (recording run 1: 7 of 11), its answer usually arrives after Aider's main
  thread has ended; litellm's post-call logging then fails at the interpreter's shutdown and the summarizer re-sends
  the identical request to its second model (the same model), which fails too: two requests, no effect on anything
  later.
- **Fausth:** host code; the replay reads the side, and whether the re-send follows, from the recording.
- **Proposal:** none (timing is the host's). Noted so a review knows a recording can legitimately show either.

## A5. An endpoint error that ends the turn, not the run (gap 9)

- **Aider:** a request it stops retrying (400, 404, a context-window error) is printed; the turn ends; the
  `--message` run exits (after a pending summary).
- **Fausth 0.7.2:** a response with `failure` that no `post_response` hook answers ends the run as `infra_failure`;
  `end` from a `post_response` hook ends it as `harness_end`. The host hands an empty reply instead, so the log shows
  an empty assistant message.
- **Proposal:** let a `post_response` `end` on a response with `failure` be logged as such (it already can be), and
  have the rebuild use it: then the log names the failure. Or a run-end reason for "the endpoint failed and the
  harness stopped" distinct from `infra_failure`. Cline (gap 7) and Grok (G10) also retry outside the engine.

## A6. Text appended to the last user message at render time

- **Aider:** the reminder (the second half of the system message) is appended to whichever user message is last in
  that request, never stored.
- **Fausth 0.7.2:** part of A1's rendering.
- **Proposal:** `add_context` on `pre_request` with placement `append_to_last_user` (this request only). Low value
  while A1 renders everything anyway; listed in the research's proposed rows.
