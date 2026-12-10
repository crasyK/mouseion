# SWE-agent main 3ea751c: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-7 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (round 7). Gap numbers are `NOTES.md`'s.

Nothing here is decided. SWE-agent is mini-swe-agent's larger sibling on the same LiteLLM path, and 0.7.2 covers it
almost entirely: its needs are about **what is shown once**: a re-ask whose two messages live for one request, and
the few decisions that come from the environment rather than the reply. The research's four proposals
(`research/swe-agent-versions/README.md`, "New rows proposed") shrink to one: a refusal after parsing and "one call per
reply" are both expressible with `post_response` (S2 says what stays the host's).

## S1. Messages shown in the next request only (gap 3) — Junie J4, fx F6, Qwen Q1

- **SWE-agent:** `forward_with_handling` re-asks with `self.messages + [assistant: <reply text>, user: <error>]`;
  the accepted reply goes into the history instead, so neither message appears in any later request; a second
  failure in a row shows only the newest pair.
- **Fausth 0.7.2:** a `retry` with `replace_context` `messages` (keep the conversation, add the two) makes the pair
  part of the conversation for good; dropping it later takes a second hook, a `pre_request` `replace_context` that
  keeps everything else once a tool result follows, and that hook has to find the pair by its shape.
- **Stand-in:** exactly that (`reask` + `history`, `run.py`); replays byte-identical on 38 captured requests.
- **Proposal:** `transient: true` on `retry` (and on the new messages of its `replace_context`): its added messages
  (a `text`, new `messages` items) are rendered in the next request only; the request after it is built as if they
  had never been added (kept messages, the reply that follows, its results). Logged as given, so a replay sees them.
  Junie's `until_tool` (J4) is the longer-lived variant of the same member; one member with two values
  (`transient: next_request | until_tool`) would serve both.

## S2. Decisions that need the environment (gap 4)

- **SWE-agent:** the blocklist is a pure function of the command line (the binding computes it), but `bash -n` runs in
  the task's container before the command, and a syntax error is a re-ask, not a tool result.
- **Fausth 0.7.2:** a `post_response` binding can ask the host anything, so the decision fits; but in a replay the
  verdict exists only in the recording (the next request carries the shell-check text), so the binding's answer is
  not a function of the log.
- **Stand-in:** the replay host reads the verdict from the next recorded request; `live` would run `bash -n` in the
  container (stubbed).
- **Proposal:** none for the spec. A Mouseion convention, as for random ids (Factory Droid DR1): "environment
  verdicts from the recording". If a later harness needs it, a `pre_tool` decision `retry` (re-ask instead of a tool
  result) would let the tool binding itself refuse after running a check, with the same message shape as S1.

## S3. An end before the next request (gap 5) — OpenHands OH6, fx F5, Cline CL2, Antigravity AG4

- **SWE-agent:** after 1,800 s of command time in total, the next step ends the run before its request
  (`_TotalExecutionTimeExceeded`, autosubmission, no request).
- **Fausth 0.7.2:** no `end` on `pre_request` (left out of 0.7.2 by decision 16).
- **Stand-in:** the live host ends the run (`host_end`); a replay ends "as far as recorded".
- **Proposal:** OH6's `end` on `pre_request`; SWE-agent is its fifth harness.

## S4. No schema check: argument names only (gap 7) — X4, D1, M5, OH3 and the "lenient schemas" rows

- **SWE-agent:** required names present and no unknown names (both re-asks, before Fausth's check would run); types and
  enums never checked, so `"insert_line": "3"` reaches the editor script, which answers.
- **Fausth 0.7.2:** the schema check fails the call; `invalid_arguments: "{reasons}"` with the host's reasons (the
  tool's output) keeps the tokens, but the log calls it failed.
- **Proposal:** X4's `check_arguments: none` (per tool), or `names` for SWE-agent's exact rule.

## Not proposed

- **Provider cache marks** (gap 8: one-part lists, `cache_control` on the last two user/tool messages): §9 leaves
  provider caching out; the wire writes them. Claude Code marks too (Messages API, one moving breakpoint): if review 7
  wants a concept, `cache: last_n_user_tool: 2` on the Chat Completions adapter would cover both.
- **Argument-name order from a Python set** (gap 12): process-dependent; a replay convention, not a spec matter.
