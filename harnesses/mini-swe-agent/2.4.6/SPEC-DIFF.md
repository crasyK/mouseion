# mini-swe-agent 2.4.6: what Fausth would need (spec diff)

Against Fausth **0.6.1** (`docs/spec-v0.6.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each entry is a concrete proposal for the round-1 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is
decided.

mini-swe-agent is the smallest harness so far, and its four needs are all about *who decides what the model sees
next*: a template for the task, a check of each reply that can throw the reply away, a tool output that ends the run,
and the model's own argument text.

## M1. Drop a reply and say why in a plain user message (gap 3) — Hermes D3

**Fausth 0.7 (the user, 2026-11-26): adopted** (`post_response` `retry` with `wrap: false`; `end`). Ported: the hook
`format_error` (NOTES.md, "On Fausth 0.7").

- **mini:** a reply without a valid bash call (none; arguments that don't parse; another tool; no `command`) is not
  kept. The model gets `format_error_template` as a plain user message (no wrapper; consecutive ones stay separate
  messages), and the request goes out again at once. None of the reply's calls run. The third in a row ends the run.
- **Fausth 0.6:** every reply is logged and rendered; bad calls are answered with tool results (§8 step 3.4); a reply
  without calls goes to `stop` hooks, whose `continue` is a wrapped user message after the kept reply (§9.3).
- **Stand-in:** `run.py` `ReplyCheck` checks the reply before the engine sees it and asks again; the adapter inserts
  the error messages (`wire.Notes.errors`). Tokens match on the synthetic recordings; the log has neither the dropped
  replies nor the errors.
- **Proposal:** Hermes D3's `post_response` event, after the `assistant` entry is logged and before the first call,
  with its `retry` decision taking two members: `text` (optional) and **`wrap`** (boolean, default true, as on
  `replace_context`): the reply is no longer rendered, `text` is added as a user message (with `wrap: false` as is,
  and not merged with an adjacent user message), and the request is made again (counts toward `max_steps`). The
  handler keeps its own count across replies (the hook input's `view` or the log shows earlier `retry` entries) and
  answers `end` on the third. With M1, mini's `format_error` hook moves from `stop` to `post_response` and its handler
  does what the host does today.
- **Recurs:** Hermes (D3: re-send on invalid JSON, recovery from empty and cut-off replies) and pi (compact-and-retry
  after a cut-off reply). **Now three harnesses**; mini is the first that needs the text unwrapped and the reply gone.

## M2. A decision that ends the run (gap 4)

**Fausth 0.7 (the user, 2026-11-26): adopted** (`end` on `post_tool` and `post_response`, `harness_end`). Ported: the
hook `submitted`.

- **mini:** after each command, if the output's first line is `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` and it exited
  0, the run ends; the reply's later calls don't run; no further request.
- **Fausth 0.6:** no decision ends a run; only limits, failures, the host or the end of the conversation (§8).
- **Stand-in:** the `submitted` hook's handler ends the run from the host: `run_end` says `host_end`, which a log reader
  can't tell from an aborted trial.
- **Proposal:** a decision `end` (member `text`, optional, logged) allowed on `post_tool` (and on D3's
  `post_response`): the run ends after that call, the reply's remaining calls are not executed and have no tool
  message, and `run_end.reason` is a new value `harness_end`. Replays exactly (it's the file's decision).
- **Recurs:** Hermes D3 proposes `end` on `post_response` (three replies with only unknown tools). One decision for
  both.

## M3. A third argument-text form: the model's own text (gap 5)

**Fausth 0.7 (the user, 2026-11-26): adopted** as `argument_text: as_sent` (§9.4). Ported: the file says `as_sent`;
the wire sends the engine's text.

- **mini:** LiteLLM keeps the provider's `arguments` string and sends it back unchanged; e.g. `{ "command" : "printf
  ü" }` goes back with its spaces and its escape.
- **Fausth 0.6:** `model_order` or `sorted_ascii`, both re-serialising (§9.4); the set is closed and grows only with a
  recorded harness that needs a third form.
- **Stand-in:** the adapter sends the reply as LiteLLM keeps it (`wire.resend`). The log's `args_text` is the
  `model_order` text, which differs when the model's text isn't in that form.
- **Proposal:** `argument_text: as_sent`: the call's argument text is `raw` (§14) byte for byte; a call without `raw`
  gets the `model_order` text. A text that isn't JSON still goes back as `{}` (unchanged rule). With `as_sent` the
  log keeps `args_text` = `raw` whenever it differs from the canonical form. Backing recording: mini-swe-agent's
  recording run 1, once it shows a model text that isn't in `model_order` form (KIT's GLM writes compact JSON, so it
  may not; the board's HF-routed GLM did too).
- **Recurs:** likely for every harness that keeps the provider's message object as history (LiteLLM- and
  SDK-object-based harnesses: SWE-agent, Aider, OpenHands in later rounds).

## M4. A user_prompt hook that rewrites the message (gap 2)

**Fausth 0.7 (the user, 2026-11-26): adopted** (`user_prompt` `replace`, §5.4). Ported: the hook `instance`.

- **mini:** the task reaches the model inside `instance_template`, rendered with the machine's uname; the model never
  sees the task alone.
- **Fausth 0.6:** a `user_prompt` hook can `deny` or `add_context` (appended, wrapped); the message itself is the
  host's text.
- **Stand-in:** the host renders the template (carried in the hook's `with`) before the engine sees the message; the
  handler answers `allow`.
- **Proposal:** `user_prompt` decision `replace` with `text`: the admitted message is `text`, rendered as is (no
  wrapper; it *is* the user message), and the `user` entry logs it; the `hook` entry keeps the decision, so the log
  shows that a template made the message. The template and its values then live in the file and the binding.
- **Recurs:** pi and Hermes put host values in the system prompt (D6, an authoring step by the user's decision); mini
  puts them in the first user message, where an authoring step can't reach because the task is only known at run
  time. Recorded so the review sees the three together.

## M5. No schema check (gap 6) — Hermes D1

- **mini:** checks only that `command` is there (as part of M1's format check); a `command` that isn't a string reaches
  the shell, which fails with `returncode -1`.
- **Stand-in:** `reasons` returns the tool's answer, `invalid_arguments: "{reasons}"`.
- **Proposal:** Hermes D1's `check_arguments: none` per tool, with M1's `post_response` doing mini's own check.
- **Recurs:** Hermes D1. **Now two harnesses.**

## Custom, not spec (stay in the runner)

- **The history is the provider's reply object** (gap 7): LiteLLM's re-send of `provider_specific_fields`, `refusal`,
  `annotations`, a null `content`, tool-call extras, `<think>` moved into `reasoning_content`. Adapter work
  (`wire.resend`), checked against LiteLLM itself. If M3 lands, only the provider fields remain custom.
- **Wire details** (gap 8): body key order (version-dependent), unstreamed, tool-message key order, `x-session-id`.
- **Retries** (gap 9): identical re-sends, wire only.
- **Templates in Jinja**: mini's texts are Jinja templates; the runner renders them with Jinja (a dependency of the
  runner, not of Fausth). Nothing to propose: once M1 and M4 exist, the handlers render them.
