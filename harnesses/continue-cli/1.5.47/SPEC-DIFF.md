# Continue CLI (`cn`) 1.5.47: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-8 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (Round 8). Gap numbers are `NOTES.md`'s.

Nothing here is decided. "Recurs" names the other entries with the same need. Most of what cn does needs nothing new:
the host values in the prompt and a tool description (`${…}` and a line block), the in-thread summary request from the
hook input's `system`, `tools` and `context`, a conversation that is only the summary, an **assistant** message
(`replace_context` `messages` accepts an assistant-only list: the research's "context with no user message" row is
covered by 0.7.2), the `continue` as a message of its own (`wrap: false`), and the reply verdicts (`post_response`
`end`).

## CN1. Values and tools that change during the run (gap 3)

- **cn:** before every request it re-reads AGENTS.md/CLAUDE.md and `.continue/rules` into the system prompt, re-reads
  the skills into Skills' description, and runs `rg --version`: a file the agent writes, or ripgrep it installs, shows
  in the next request (the Search tool appears after AskQuestion).
- **Fausth 0.7.2:** host values are filled once, at load (and in hooks' `with` when they fire); tools can't come and
  go except by a reload (§12.3).
- **Stand-in:** the runner reloads the file with the new values (harness-rg.yaml for the tool set) at the step
  boundary; the log gets `harness_changed` and a new `system` entry.
- **Proposal:** (a) declared host values may be marked `refresh: request`: the engine asks the host for them before
  each request and re-fills `prompt` and tool descriptions (logging a `system` entry when the prompt changes), without
  a reload; (b) a tool may carry `when: ${NAME}`: offered only while the value isn't `""`. Recommendation: (a) and (b)
  together; a reload works but logs the harness as changed when only the machine did.
- **Recurs:** Crush CR1 (`rg`/`gh` lines by the image's PATH, fixed at start), MiniMax Code's git flag (fixed): the
  first harness I know of that recomputes them per request.

## CN2. The argument text of the last successful parse (gap 4)

- **cn:** after every argument delta it tries `JSON.parse` of the text so far; a success replaces the arguments. The
  final text may be invalid while an earlier prefix parsed (`{"a": 1}` then ` junk`): the prefix's value goes back.
  Text that never parsed goes back as `{}`.
- **Fausth 0.7.2:** a call's argument text is computed from `raw` or `args`; `malformed` text goes back as `{}`.
- **Stand-in:** the host hands the engine cn's parse as `args` without `raw` (`model_order` writes it).
- **Proposal:** none; the host's reader decides what a call's arguments are, and `model_order` of them is cn's text.
- **Recurs:** MiMo Code (the last parsable fragment kept), Kilo and ZCode (a call completes once its arguments parse).

## CN3. Only required parameters checked (gap 7)

- **cn:** an unknown tool, then the first required parameter that is missing or `null`; types are never checked (a
  number for a path reaches the tool, whose `preprocess` error is the result, without a prefix).
- **Fausth 0.7.2:** every call is checked against the full input schema; the host may word the reasons (§8.1).
- **Stand-in:** `invalid_arguments: "{reasons}"`, the host's reasons = cn's recorded text; the log marks such calls
  failed where cn ran them.
- **Proposal:** X4's per-tool `check_arguments: schema | required | none`, with `required` = presence and non-null of
  `required` members only (Crush CR6's level).
- **Recurs:** the "No schema check" rows: 18 harnesses with this one (Code Puppy the 17th).

## CN4. Messages left out of one request only (gap 9)

- **cn:** when its estimate says a request doesn't fit (window − 35 %), it drops the newest history items
  (pruneLastMessage: the last call with its results, or the last user turn) from **that** request; the history keeps
  them. Its summary request is pruned the same way, down to the prompt alone.
- **Fausth 0.7.2:** a `replace_context` changes the conversation for every later request.
- **Stand-in:** the wire's `prune` (replay: as many times as the recorded request is shorter; live: not ported).
- **Proposal:** a `pre_request` decision `omit: n` (the newest n messages left out of this request only, logged); or
  `transient: true` on `replace_context` (the SWE-agent S1 / Junie J4 rows' member).
- **Recurs:** the "Messages shown in the next request only" rows (SWE-agent S1, Junie J4, fx F6, Qwen Q1), in reverse.

## CN5. A tool's limits depend on the reply's other calls (gap 11)

- **cn:** Bash (1,000 lines / 50,000 characters) and Read (5,000 lines / 100,000 characters) divide their limits by the
  number of the reply's calls that passed the checks and add a note saying so.
- **Fausth 0.7.2:** a binding gets its own arguments only.
- **Stand-in:** the host knows the reply (replay: the recorded results).
- **Proposal:** none in the spec (host); if tool packs come, give them the step's call count.
- **Recurs:** none so far. Custom.

## CN6. The run ends once the reply's calls are done (gap 12)

- **cn:** Exit (exit 1), AskQuestion (nothing answers in headless mode) and a Bash command its security policy blocks
  end the run after the whole batch has run (the other calls still run); no further request.
- **Fausth 0.7.2:** `end` on `post_tool` stops the reply's later calls; nothing ends a run between the last call and
  the next request.
- **Stand-in:** `post_tool` `end` on the reply's last call; when that call never reaches `post_tool` (unknown or
  refused), the `pre_request` binding ends the run (`host_end`).
- **Proposal:** OH6's `end` on `pre_request` (or a `post_step` event), as in CR3.
- **Recurs:** OpenHands OH6, fx F5, Cline CL2, Antigravity AG4, SWE-agent S3, Crush CR3.

## CN7. Attempts that never reach the engine, and a retry that extends the reply (gap 14)

- **cn:** identical re-sends (the SDK's 2 for HTTP errors, then cn's backoff, up to 10); a stream that breaks after
  output is re-sent and the new attempt's deltas are appended to the reply already streamed (text concatenated, calls
  merged by id); a request abandoned before any response (the SDK's 600 s timeout, or a dropped connection) is
  re-sent by the SDK with the next retry count, up to 2 times, and after that the run ends (`Connection error.`)
  (NOTES correction 6).
- **Fausth 0.7.2:** one response per request; the host retries inside the model call.
- **Stand-in:** the host's `Replayer.exchange` (identical next request = retry; a broken stream's chunks kept; an
  abandoned request without a response followed by the same bytes = the SDK's retry, its retry-count header checked).
- **Proposal:** G10's `attempt` entry; the concatenation stays the host's (the response the engine sees is what cn
  stored).
- **Recurs:** the "attempts" rows (Grok G10, Crush CR7, Trae T5, Code Puppy and others): 15 harnesses with this one.

## CN8. The UTC date (gap 2)

- **cn:** `Today's date:` is the UTC date (`toISOString`), fixed at start.
- **Fausth 0.7.2:** the standard `${DATE}` is the local date.
- **Stand-in:** a declared name, `${DATE_UTC}`.
- **Proposal:** none (a declared name is the spec's answer for another form); in Terminal-Bench containers the two
  agree (UTC).
- **Recurs:** — . Custom.
