# Prime Agent 0.10.5: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round 5 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (Round 5). Gap numbers are `NOTES.md`'s.

Nothing here is decided. What 0.7.2 already covers, used as is: the digest as a context message (`message: {role:
user, group}`), unwrapped `add_context` and `continue` (`wrap: false`), argument repair (`pre_check` `modify` with
`shown`), host values with a paragraph block (`${if CONTEXT_FILES}`), `post_response` `end`.

## P1. Harness messages from the environment, unwrapped (gap 1)

- **Prime:** the kernel pushes notices (`[bash-done pid:N exit:M]\n\nCommand: "<cmd>"`, also `[factory-progress …]`)
  onto a one-at-a-time steering queue: after a tool batch the next request carries one as a user message of its own,
  after the tool results; after the last answer one wakes the run (the model is asked again). They are custom
  messages in the session (the summary serializes them as `[User]`, the refine conversation leaves them out).
- **Fausth 0.7.2:** an interrupt (§11) is the concept, but it is rendered with `<interrupt source="…">` around the
  text, and a delivered interrupt doesn't wake a run that has ended its turn.
- **Stand-in:** `pre_request` hook `harness-messages` (`add_context`, `wrap: false`) and `stop` hook `wake`
  (`continue`, `wrap: false`); the host knows the text (replay: the recording's next request; live: the kernel).
- **Proposal:** an interrupt source may be declared `wrap: false` (`interrupts: {bash-done: {wrap: false}}`): its text
  is then a user message of its own, and an interrupt queued when the model answers without calls is delivered
  before `stop` hooks run, continuing the turn (counted like a `continue`). The host's `interrupts(step)` already
  exists.
- **Recurs:** OpenClaw (runtime context as a user message), Kimi Code K2 (reminders as messages of their own), Codex
  (none); researched: omp's async notices.

## P2. Compaction at the turn boundary only (gap 2)

- **Prime:** the threshold (`min(max(⌊0.95 W⌋, keep + 2·reserve + 1), W − maxTokens − max(reserve, 4096))`) is checked
  before a user message is admitted and after the run settles, never between steps. In a one-prompt print run it fires
  after the final answer, so its requests are side requests and the new history is never sent.
- **Fausth 0.7.2:** compaction is a `pre_request` hook (Appendix A.3), checked before every request; a `stop` hook
  that compacts has no request after it to change.
- **Stand-in:** the `stop` hook `turn-boundary` (and the failed-reply hook) runs the host's port of Prime's arm; the
  engine's context is left as it is.
- **Proposal:** none for the spec beyond Appendix A: a recipe "compaction at the turn boundary" (`stop` hook → binding
  that launches the summary run, §13.1) and the note that a compaction after the last answer of a one-shot run
  produces only side requests. If it recurs, a `pre_request` `with: {at: turn_start}` convention.
- **Recurs:** pi's own compaction runs before each request; Hermes and OpenCode summarize after a reply; none so far
  only at turn boundaries.

## P3. A chain of side requests, each fed by the previous answer (gap 2)

- **Prime:** after a compaction, the auto-refine review (`Return JSON only: {"shouldRefine": …}`); only if it says
  `true` a /refine request whose instructions quote the review's rationale and instructions. Neither is in the
  conversation.
- **Fausth 0.7.2:** §13.1 bindings launch one run per hook; a second run conditioned on the first's parsed output is
  host logic.
- **Stand-in:** host (`boundary.rs`).
- **Proposal:** a binding's `then:` with a condition on the launched run's last text read as JSON (`when: {path:
  shouldRefine, eq: true}`, `core_last_result`'s path syntax) and `${…}` values taken from it for the next run's
  `with`. Collected only; one harness so far.
- **Recurs:** Hermes's title (one request, no chain); Aider's commit message after an edit (A2).

## P4. Repaired text shown apart from the checked arguments (gap 4)

- **Prime:** the stream parser repairs the text (the repaired object goes back), and the validator coerces types for
  the run only. With both (malformed JSON *and* a wrong type) the history shows the repaired, uncoerced object.
- **Fausth 0.7.2:** `shown: modified` shows the modified (checked) arguments; `args_text` must read as `args`.
- **Stand-in:** none (the corner case would show the coerced object).
- **Proposal:** Cline CL3's `shown: text` with any `args_text` (a text that needn't read as `args`).
- **Recurs:** Cline CL3, Hermes D2, OpenClaw's coercion.

## P5. A validator that isn't JSON Schema (gap 5)

- **Prime:** its own checker after coercion (`validation.rs`): integers must be serde integers (`5.0` fails), unknown
  types pass, `Unknown validation error` when nothing is found.
- **Fausth 0.7.2:** the engine's JSON Schema verdict decides; the host can only word the reasons.
- **Stand-in:** `pre_check` coercion and host `reasons()`; the rare disagreements remain (gap 5).
- **Proposal:** X4's `check_arguments: none` with OH3's `pre_check` decision `reject` (with `text`), so a harness's own
  validator decides and words the failure.
- **Recurs:** "Lenient schemas, the harness's own words" (Cline, MiMo, OpenHands OH3, X4, D1, M5).

## P6. A tool result's error flag beyond the text (gap 10)

- **Prime:** a python result is an error when the kernel's status is `error` or `aborted` (an exception, a timeout);
  the flag doesn't reach the model's turn, but the refine conversation labels the result `[Tool result (python_repl,
  error) #n]`.
- **Fausth 0.7.2:** `ok: false` and `tool_error: "{error}"` give the same text and keep the flag in the log; the
  neutral tool message has no flag.
- **Stand-in:** the tool pack answers `ok: false` where the recorded refine conversation says error.
- **Proposal:** Gemini CLI GC5's `ok: false` on failed tool messages in the neutral request.
- **Recurs:** Gemini CLI GC5, Kilo K4.
