# PR-Agent 0.51.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a single-call, template-driven tool?

**Yes, and the bytes match** (static check ALL OK; the recordings in `runs/2026-12-10-pr-agent-rec1/`). The form is
mini-swe-agent's and AIDE's: a `pre_request` hook answers `replace_context` with the rendered user prompt as the
one message and `system`; the run ends after one text reply. What stays host code is large for a single request:
the templates' rendering and above all the **diff** (about 580 lines of provider and patch logic producing one
variable). That follows the spec's principle that a harness's data preparation is the host's; the file can say
neither "render this Jinja2" nor "the PR's diff, extended and numbered".

## P1. Templates in a richer language than `${NAME}` (gap 1)

- **PR-Agent:** every prompt is a Jinja2 template with `{%- if %}`/`{%- for %}` blocks and filters (`trim`), rendered
  in a `SandboxedEnvironment` with `StrictUndefined`.
- **Fausth 0.7.5:** `${NAME}` substitution, line `${if}` blocks (0.7.2); no loops, no filters, no whitespace control.
- **Stand-in:** the templates sit verbatim in the hook's `with`; the handler renders them with Jinja2.
- **Proposal:** a declared template engine on a text (`template: jinja2-sandboxed` with `vars:`), rendered by the
  engine with the host's values; or keep it host-side and say so in §2 (a handler may render `with` texts in any
  engine, logged as the rendered text). Recommendation: the latter; Jinja2 isn't portable to the TS and Rust engines
  byte for byte without a reimplementation.
- **Recurs:** mini-swe-agent (Jinja2), AIDE (Python f-strings), likely every Python harness with prompt files.

## P2. Several prompts selected by an input (gap 2)

- **PR-Agent:** the command picks one of three template pairs and a different set of variables.
- **Fausth 0.7.5:** a handler can choose among `with` entries; the choice is invisible in the log (only the result).
- **Stand-in:** `with.<command>`; the handler reads the command from the engine's user message.
- **Proposal:** none needed for the bytes; AIDE's A2 (values given with a decision, and logged) would also log which
  entry was chosen.

## P3. A derived input built by host code from the world (gap 3)

- **PR-Agent:** the diff variable is a pipeline over the provider's raw answers (ignore globs, language filter,
  sorting, context extension, hunks with line numbers, deleted-file notices, a token-budget branch).
- **Fausth 0.7.5:** host values are opaque strings; the file can't name what they are made from.
- **Stand-in:** `prdiff.py`, from the world log.
- **Proposal:** none for the spec (it is world-to-context code, like a tool's result formatting); a note in §2.1 that
  a host value may be a computed function of the world, documented in the entry. Logged as filled text already.

## P4. The provider SDK's retry policy (gap 4)

- **PR-Agent:** tenacity around LiteLLM: up to 4 more on 429/5xx/connection, one more on another error or an empty
  answer, none on 4xx; with fallback models it would move to the next model.
- **Fausth 0.7.5:** `attempt` log entries (0.7.3) record resends; the policy is the host's.
- **Proposal:** none; recurs in every entry (Hermes, Vanna V3). A fallback-model chain (`model: [a, b]`) would be a
  request parameter if a harness needs it on the wire (not exercised: `fallback_models = []`).

## P5. The date and a per-run random nonce (gaps 5, 6)

- `${DATE}` as a host value is covered (Vanna V7). The nonces are rendered into a prompt variable and appear only
  around commit messages; for the local provider they never reach a request. If a hosted provider were recorded,
  each request would carry fresh random text: the world log would have to record the nonce (as AIDE logs
  `random`'s state). No proposal now.

## Fausth 0.7.7's lenient reply check: not used

0.7.7's `reply_check {lenient}` (the user's decision 41) reads JSON only; YAML repair, which PR-Agent's
`load_yaml` does on the review reply, is left for a later item (the brief left the choice open). Nothing moves
either way: PR-Agent reads the YAML after the run's one request, and no request depends on it (NOTES.md, gap 7).
